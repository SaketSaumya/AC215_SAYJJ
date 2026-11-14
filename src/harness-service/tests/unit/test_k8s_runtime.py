"""K8sK6Runtime with in-memory Kubernetes and GCS fakes (no cluster, no network)."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from atlas_contracts.execution import ExecutionStatus
from atlas_harness.executor.executor import ExperimentExecutor
from atlas_harness.executor.k6.k8s_runtime import (
    GcsArtifactStore, InClusterKubeApi, K8sK6Runtime, K8sRuntimeSettings, describe_manifests,
)


class FakeKube:
    """Stores objects; a created Job finishes according to `mode` and `store` receives the upload."""

    def __init__(self, store, mode="success", exit_code=0):
        self.store, self.mode, self.exit_code = store, mode, exit_code
        self.objects: dict[tuple[str, str], dict] = {}
        self.deleted: list[tuple[str, str]] = []
        self.polls = 0
        self.fail_delete = False

    async def create(self, kind, body):
        name = body["metadata"]["name"]
        if (kind, name) in self.objects:
            raise RuntimeError("409 AlreadyExists")
        self.objects[(kind, name)] = body
        return body

    async def get(self, kind, name):
        body = self.objects.get((kind, name))
        if body is None or kind != "jobs":
            return body
        self.polls += 1
        if self.mode == "hang" or self.polls < 2:
            return {**body, "status": {"active": 1}}
        env = {e["name"]: e["value"] for e in body["spec"]["template"]["spec"]["containers"][0]["env"]}
        prefix = env["ATLAS_PREFIX"]
        if self.mode in {"success", "partial_upload"}:
            self.store.put(f"{prefix}/stdout.log", b"k6 output")
            if self.mode == "success":
                self.store.put(f"{prefix}/summary.json", b'{"metrics": {}}')
                self.store.put(f"{prefix}/metrics.json.gz", b"gz")
                self.store.put(f"{prefix}/exit_code", f"{self.exit_code}\n".encode())
            return {**body, "status": {"conditions": [{"type": "Complete", "status": "True"}]}}
        if self.mode == "deadline":
            return {**body, "status": {"conditions": [
                {"type": "Failed", "status": "True", "reason": "DeadlineExceeded"}]}}
        if self.mode == "image_pull":
            return {**body, "status": {"conditions": [
                {"type": "Failed", "status": "True", "reason": "BackoffLimitExceeded"}]}}
        raise AssertionError(self.mode)

    async def delete(self, kind, name):
        if self.fail_delete:
            raise RuntimeError("500")
        self.deleted.append((kind, name))
        self.objects.pop((kind, name), None)

    async def list(self, kind, label_selector):
        assert kind == "pods" and label_selector.startswith("job-name=atlas-k6-")
        return [{"status": {"initContainerStatuses": [
            {"name": "k6", "state": {"waiting": {"reason": "ErrImagePull"}}}]}}]


class FakeStore:
    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def put(self, name, data):
        assert name not in self.objects, "bucket forbids overwrites"
        self.objects[name] = data

    async def download(self, object_name, destination: Path):
        if object_name not in self.objects:
            return False
        destination.write_bytes(self.objects[object_name])
        return True


def make(tmp_path, mode="success", exit_code=0, **settings):
    store = FakeStore()
    kube = FakeKube(store, mode, exit_code)
    runtime = K8sK6Runtime(
        K8sRuntimeSettings(state_dir=tmp_path / "runs", bucket="test-bucket", poll_interval_seconds=0.01,
                           **settings),
        kube=kube, store=store,
    )
    return runtime, kube, store


def test_success_downloads_artifacts_and_removes_only_its_job(tmp_path, execution_input):
    runtime, kube, store = make(tmp_path)
    record = asyncio.run(runtime.run(execution_input))

    assert record.status == ExecutionStatus.SUCCEEDED and record.result.exit_code == 0
    artifacts = record.result.artifacts
    assert Path(artifacts.raw_metrics).name == "metrics.json.gz" and Path(artifacts.raw_metrics).is_file()
    assert Path(artifacts.summary).is_file() and Path(artifacts.script).is_file()
    assert record.container_id.startswith("atlas-k6-")
    assert ("jobs", record.container_id) in kube.deleted and ("configmaps", record.container_id) in kube.deleted
    assert kube.objects == {}

    directory = Path(artifacts.summary).parent
    gcs = json.loads((directory / "gcs.json").read_text())
    assert gcs["summary.json"].startswith("gs://test-bucket/campaigns/campaign-1/runs/run-1/")
    # The record itself names the durable copies, so they reach the Coordinator's stores.
    remote = record.result.remote_artifacts
    assert remote.raw_metrics == gcs["metrics.json.gz"] and remote.summary == gcs["summary.json"]
    assert remote.stdout == gcs["stdout.log"] and remote.script is None and remote.stderr is None
    assert remote.raw_metrics.removeprefix("gs://test-bucket/") in store.objects
    assert json.loads((directory / "operation.json").read_text())["cleanup_complete"] is True
    assert runtime.read_record(execution_input) == record
    assert not runtime.needs_recovery(execution_input)


def test_job_manifest_follows_execution_rules(tmp_path, execution_input):
    runtime, _, _ = make(tmp_path)
    manifests = describe_manifests(runtime, execution_input)
    job, configmap = manifests["job"], manifests["configmap"]
    spec = job["spec"]
    pod = spec["template"]["spec"]

    assert spec["backoffLimit"] == 0
    assert spec["activeDeadlineSeconds"] == int(execution_input.experiment_spec.load.total_duration_seconds + 180)
    assert pod["serviceAccountName"] == "atlas-artifacts" and pod["restartPolicy"] == "Never"
    k6 = pod["initContainers"][0]
    assert k6["image"] == "grafana/k6:1.0.0"
    assert k6["resources"]["requests"] == k6["resources"]["limits"]
    assert k6["securityContext"]["allowPrivilegeEscalation"] is False
    # runAsNonRoot is only admissible with a numeric UID (the image names its user).
    assert k6["securityContext"]["runAsNonRoot"] is True and k6["securityContext"]["runAsUser"] == 12345
    assert "--if-generation-match=0" in pod["containers"][0]["command"][2]
    assert configmap["data"]["script.js"].strip()
    assert job["metadata"]["labels"]["atlas.io/role"] == "loadgen"
    assert pod["volumes"][0]["configMap"]["name"] == job["metadata"]["name"] == configmap["metadata"]["name"]


@pytest.mark.parametrize("exit_code, status, aborted_by", [
    (23, ExecutionStatus.FAILED, None),
    (99, ExecutionStatus.SUCCEEDED, "THRESHOLD"),
])
def test_k6_exit_codes(tmp_path, execution_input, exit_code, status, aborted_by):
    runtime, _, _ = make(tmp_path, exit_code=exit_code)
    record = asyncio.run(runtime.run(execution_input))
    assert record.status == status
    assert record.result.exit_code == exit_code and record.result.aborted_by == aborted_by


def test_kubernetes_deadline_is_timed_out(tmp_path, execution_input):
    runtime, kube, _ = make(tmp_path, mode="deadline")
    record = asyncio.run(runtime.run(execution_input))
    assert record.status == ExecutionStatus.TIMED_OUT and record.result.aborted_by == "TIMEOUT"
    assert kube.objects == {}


def test_missing_upload_reports_pod_failure(tmp_path, execution_input):
    runtime, _, _ = make(tmp_path, mode="image_pull")
    record = asyncio.run(runtime.run(execution_input))
    assert record.status == ExecutionStatus.FAILED
    assert "ErrImagePull" in record.reason
    assert record.result.remote_artifacts is None  # nothing was uploaded, so nothing is claimed


def test_incomplete_upload_keeps_partial_output(tmp_path, execution_input):
    runtime, _, _ = make(tmp_path, mode="partial_upload")
    record = asyncio.run(runtime.run(execution_input))
    assert record.status == ExecutionStatus.FAILED
    assert record.result.artifacts.stdout and not record.result.artifacts.raw_metrics
    remote = record.result.remote_artifacts
    assert remote.stdout.endswith("/stdout.log") and remote.raw_metrics is None and remote.summary is None


def test_cancel_deletes_job_and_propagates(tmp_path, execution_input):
    runtime, kube, _ = make(tmp_path, mode="hang")

    async def scenario():
        task = asyncio.create_task(runtime.run(execution_input))
        while not kube.objects:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    record = runtime.read_record(execution_input)
    assert record.status == ExecutionStatus.CANCELLED and record.result.aborted_by == "TASK_CANCELLED"
    assert kube.objects == {}


def test_cleanup_failure_is_not_success(tmp_path, execution_input):
    runtime, kube, _ = make(tmp_path)
    kube.fail_delete = True
    record = asyncio.run(runtime.run(execution_input))
    assert record.status == ExecutionStatus.FAILED and "Cleanup failed" in record.reason
    assert runtime.needs_recovery(execution_input)


def test_existing_run_is_rejected_before_cluster_changes(tmp_path, execution_input):
    runtime, kube, _ = make(tmp_path)
    asyncio.run(runtime.run(execution_input))
    created = dict(kube.objects)
    with pytest.raises(FileExistsError):
        asyncio.run(runtime.run(execution_input))
    assert kube.objects == created


def test_recovery_cleans_up_without_replaying(tmp_path, execution_input):
    runtime, kube, _ = make(tmp_path, mode="hang")

    async def interrupted():
        task = asyncio.create_task(runtime.run(execution_input))
        while not kube.objects:
            await asyncio.sleep(0.01)
        # Simulate a process crash: the task dies without running its cleanup.
        kube_snapshot = dict(kube.objects)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return kube_snapshot

    snapshot = asyncio.run(interrupted())
    directory = runtime.record_directory(execution_input)
    # Rewind to the crashed state: Job still present, cleanup not recorded, record RUNNING.
    kube.objects.update(snapshot)
    operation = json.loads((directory / "operation.json").read_text())
    operation.pop("cleanup_complete")
    (directory / "operation.json").write_text(json.dumps(operation))
    record = runtime.read_record(execution_input)
    running = record.model_copy(update={"status": ExecutionStatus.RUNNING, "finished_at": None, "result": None,
                                         "reason": None})
    (directory / "record.json").write_text(running.model_dump_json())
    jobs_before = len([k for k in kube.objects if k[0] == "jobs"])

    recovered = asyncio.run(runtime.recover(execution_input))
    assert recovered.status == ExecutionStatus.FAILED and recovered.result.aborted_by == "PROCESS_RESTART"
    assert kube.objects == {} and jobs_before == 1
    assert not runtime.needs_recovery(execution_input)
    assert recovered.result.remote_artifacts is None  # the interrupted Job had uploaded nothing


def test_recovery_reports_what_the_interrupted_job_had_uploaded(tmp_path, execution_input):
    runtime, kube, store = make(tmp_path, mode="hang")

    async def crash_after_partial_upload():
        task = asyncio.create_task(runtime.run(execution_input))
        while not kube.objects:
            await asyncio.sleep(0.01)
        snapshot = dict(kube.objects)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return snapshot

    snapshot = asyncio.run(crash_after_partial_upload())
    directory = runtime.record_directory(execution_input)
    kube.objects.update(snapshot)
    operation = json.loads((directory / "operation.json").read_text())
    operation.pop("cleanup_complete")
    (directory / "operation.json").write_text(json.dumps(operation))
    record = runtime.read_record(execution_input)
    running = record.model_copy(update={"status": ExecutionStatus.RUNNING, "finished_at": None, "result": None,
                                         "reason": None})
    (directory / "record.json").write_text(running.model_dump_json())
    store.put(f"{operation['gcs_prefix']}/stdout.log", b"k6 output")  # the uploader got this far

    recovered = asyncio.run(runtime.recover(execution_input))
    assert recovered.status == ExecutionStatus.FAILED
    assert recovered.result.remote_artifacts.stdout == f"gs://test-bucket/{operation['gcs_prefix']}/stdout.log"
    assert recovered.result.remote_artifacts.raw_metrics is None


def test_in_cluster_service_dns_is_accepted(tmp_path, execution_input):
    deployment = execution_input.deployment.model_copy(update={
        "service_endpoint": "http://target-test.atlas.svc.cluster.local:80"})
    request = execution_input.model_copy(update={"deployment": deployment})
    runtime, _, _ = make(tmp_path)
    assert asyncio.run(runtime.run(request)).status == ExecutionStatus.SUCCEEDED

    other = execution_input.deployment.model_copy(update={"service_endpoint": "http://evil-target-test:80"})
    with pytest.raises(ValueError, match="service name"):
        asyncio.run(make(tmp_path / "b")[0].run(execution_input.model_copy(update={"deployment": other})))


def test_executor_drives_the_kubernetes_runtime(tmp_path, execution_input):
    runtime, kube, _ = make(tmp_path)

    async def verify(request):
        return None

    async def scenario():
        async with ExperimentExecutor(verify_execution=verify, state_dir=tmp_path / "executor",
                                      runtime=runtime) as executor:
            handle = await executor.submit(execution_input, idempotency_key="k1")
            return await executor.wait(handle.run_id)

    record = asyncio.run(scenario())
    assert record.status == ExecutionStatus.SUCCEEDED and kube.objects == {}


def test_backend_switch(tmp_path):
    from atlas_harness.api.app import build_runtime
    from atlas_harness.config import HarnessSettings
    from atlas_harness.executor.k6.runtime import K6Runtime

    assert isinstance(build_runtime(HarnessSettings(), tmp_path), K6Runtime)
    with pytest.raises(RuntimeError, match="inside Kubernetes"):
        build_runtime(HarnessSettings(executor_backend="kubernetes"), tmp_path)  # no cluster here


def test_kube_api_paths_and_not_found(tmp_path, monkeypatch):
    token = tmp_path / "token"
    token.write_text("abc\n")
    seen = []

    def handler(request: httpx.Request):
        seen.append((request.method, request.url.path, request.headers["Authorization"]))
        if request.method == "GET":
            return httpx.Response(404)
        return httpx.Response(201, json={"ok": True})

    api = InClusterKubeApi("atlas", base_url="https://k8s.test", token_path=token, ca_path=tmp_path / "none")
    api._client = httpx.AsyncClient(base_url="https://k8s.test", transport=httpx.MockTransport(handler))

    async def scenario():
        assert await api.get("jobs", "atlas-k6-x") is None
        await api.create("configmaps", {"metadata": {"name": "x"}})
        await api.delete("jobs", "atlas-k6-x")

    asyncio.run(scenario())
    assert seen == [
        ("GET", "/apis/batch/v1/namespaces/atlas/jobs/atlas-k6-x", "Bearer abc"),
        ("POST", "/api/v1/namespaces/atlas/configmaps", "Bearer abc"),
        ("DELETE", "/apis/batch/v1/namespaces/atlas/jobs/atlas-k6-x", "Bearer abc"),
    ]


def test_gcs_download(tmp_path):
    def handler(request: httpx.Request):
        if request.url.host == "metadata.google.internal":
            assert request.headers["Metadata-Flavor"] == "Google"
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        assert request.headers["Authorization"] == "Bearer t"
        assert request.url.params["alt"] == "media"
        if b"missing" in request.url.raw_path:
            return httpx.Response(404)
        assert b"/o/campaigns%2Fc%2Fsummary.json" in request.url.raw_path
        return httpx.Response(200, content=b"{}")

    store = GcsArtifactStore("bucket")
    store._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def scenario():
        assert await store.download("campaigns/c/summary.json", tmp_path / "summary.json")
        assert not await store.download("campaigns/c/missing", tmp_path / "missing")

    asyncio.run(scenario())
    assert (tmp_path / "summary.json").read_bytes() == b"{}"
    assert not (tmp_path / "missing").exists()
