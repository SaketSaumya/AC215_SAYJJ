"""Kubernetes k6 runner (GKE). Internal primitive, not an authorization boundary.

Same contract as the single-host ``K6Runtime``: the ``ExperimentExecutor`` owns
submit/status/cancel, idempotency and host ownership, and calls ``run``,
``read_record``, ``needs_recovery`` and ``recover``. Only the mechanism differs:

* the rendered script goes into a ConfigMap and k6 runs as a Kubernetes Job;
* inside the Job, k6 writes its files to an ``emptyDir``; an uploader container
  then copies them to GCS under a unique prefix (``--if-generation-match=0``:
  the bucket forbids overwrites) and uploads ``exit_code`` last, as the
  completion signal;
* the harness downloads the files back into the local run directory, so
  ``result.artifacts`` keep local paths. ``result.remote_artifacts`` (and
  ``gcs.json`` in the run directory) record the durable GCS copies, which the
  Result Processor falls back to when the local file is gone.

The harness Pod needs Kubernetes RBAC for Jobs, ConfigMaps and Pods in the
namespace (``infra/kubernetes/harness/executor-rbac.yaml``) and read access to
the bucket. The Job Pod uses the ``atlas-artifacts`` ServiceAccount (Workload
Identity, create/read only). Both clients use only ``httpx``: the in-cluster
Kubernetes REST API and the GCS JSON API with a metadata-server token.
"""

import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time
from typing import Any, Protocol
from urllib.parse import quote, urlsplit
import uuid

import httpx
from pydantic import BaseModel, ConfigDict, Field

from atlas_contracts.campaign import TargetType
from atlas_contracts.execution import (
    ExecutionArtifacts, ExecutionInput, ExecutionRecord, ExecutionStatus, RawExecutionResults, TERMINAL_STATUSES,
)
from .flow_script import flow_environment
from .renderer import render_script
from .targets import check_endpoint_run


NAME_PATTERN = re.compile(r"atlas-k6-[a-f0-9]{32}")
# exit_code is written last by the uploader: its presence means the upload finished.
ARTIFACT_FILES = ("summary.json", "metrics.json.gz", "stdout.log", "stderr.log")
COMPLETION_FILE = "exit_code"
THRESHOLD_EXIT_CODE = 99  # k6: thresholds crossed with abortOnFail


# ---------- settings ----------

class K8sRuntimeSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    state_dir: Path = Path("runtime-artifacts/execution")
    namespace: str = Field(default="atlas", min_length=1)
    service_account: str = Field(default="atlas-artifacts", min_length=1)
    bucket: str = Field(min_length=1)
    artifact_prefix: str = "campaigns"
    gcp_project: str | None = None
    image: str = Field(default="grafana/k6:1.0.0", min_length=1)
    k6_uid: int = Field(default=12345, gt=0, strict=True)  # UID of the "k6" user in grafana/k6 images
    uploader_image: str = Field(default="gcr.io/google.com/cloudsdktool/google-cloud-cli:slim", min_length=1)
    cpu: float = Field(default=1.0, gt=0, allow_inf_nan=False)
    memory_mb: int = Field(default=512, gt=0, strict=True)
    ephemeral_storage_mb: int = Field(default=2048, gt=0, strict=True)
    # Autopilot may need a minute or more to schedule a new Pod, plus the upload.
    overhead_seconds: float = Field(default=180, gt=0, allow_inf_nan=False)
    poll_interval_seconds: float = Field(default=3, gt=0, allow_inf_nan=False)
    api_timeout_seconds: float = Field(default=15, gt=0, allow_inf_nan=False)
    ttl_seconds_after_finished: int = Field(default=3600, ge=0, strict=True)


# ---------- clients ----------

class KubeApi(Protocol):
    async def create(self, kind: str, body: dict) -> dict: ...
    async def get(self, kind: str, name: str) -> dict | None: ...
    async def delete(self, kind: str, name: str) -> None: ...  # already gone is success
    async def list(self, kind: str, label_selector: str) -> list[dict]: ...


class ArtifactStore(Protocol):
    async def download(self, object_name: str, destination: Path) -> bool: ...  # False if absent


_KIND_PATHS = {
    "jobs": "/apis/batch/v1/namespaces/{ns}/jobs",
    "configmaps": "/api/v1/namespaces/{ns}/configmaps",
    "pods": "/api/v1/namespaces/{ns}/pods",
}


class InClusterKubeApi:
    """Minimal Kubernetes REST client using the Pod's ServiceAccount token."""

    SA_DIR = Path("/var/run/secrets/kubernetes.io/serviceaccount")

    def __init__(self, namespace: str, timeout: float = 15, *, base_url: str | None = None,
                 token_path: Path | None = None, ca_path: Path | None = None):
        import os

        host, port = os.environ.get("KUBERNETES_SERVICE_HOST"), os.environ.get("KUBERNETES_SERVICE_PORT", "443")
        if base_url is None and not host:
            raise RuntimeError("Not running inside Kubernetes (KUBERNETES_SERVICE_HOST is unset)")
        self.namespace = namespace
        self.token_path = token_path or self.SA_DIR / "token"
        ca = ca_path or self.SA_DIR / "ca.crt"
        host = f"[{host}]" if host and ":" in host else host
        self._client = httpx.AsyncClient(
            base_url=base_url or f"https://{host}:{port}", timeout=timeout,
            verify=str(ca) if ca.exists() else True,
        )

    def _headers(self):
        # Projected tokens rotate, so read the file on every request.
        return {"Authorization": "Bearer " + self.token_path.read_text().strip()}

    def _path(self, kind, name=None):
        path = _KIND_PATHS[kind].format(ns=self.namespace)
        return f"{path}/{name}" if name else path

    async def create(self, kind, body):
        response = await self._client.post(self._path(kind), json=body, headers=self._headers())
        response.raise_for_status()
        return response.json()

    async def get(self, kind, name):
        response = await self._client.get(self._path(kind, name), headers=self._headers())
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    async def delete(self, kind, name):
        response = await self._client.request(
            "DELETE", self._path(kind, name), headers=self._headers(),
            json={"kind": "DeleteOptions", "apiVersion": "v1", "propagationPolicy": "Background"},
        )
        if response.status_code not in (200, 202, 404):
            response.raise_for_status()

    async def list(self, kind, label_selector):
        response = await self._client.get(
            self._path(kind), params={"labelSelector": label_selector}, headers=self._headers(),
        )
        response.raise_for_status()
        return response.json().get("items", [])


class GcsArtifactStore:
    """Reads objects with the GCS JSON API and a GKE metadata-server token."""

    TOKEN_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"

    def __init__(self, bucket: str, timeout: float = 60):
        self.bucket = bucket
        self._client = httpx.AsyncClient(timeout=timeout)
        self._token: tuple[str, float] | None = None

    async def _access_token(self):
        if self._token and self._token[1] > time.monotonic() + 60:
            return self._token[0]
        response = await self._client.get(self.TOKEN_URL, headers={"Metadata-Flavor": "Google"})
        response.raise_for_status()
        data = response.json()
        self._token = (data["access_token"], time.monotonic() + float(data.get("expires_in", 300)))
        return self._token[0]

    async def download(self, object_name, destination):
        url = (f"https://storage.googleapis.com/storage/v1/b/{quote(self.bucket, safe='')}"
               f"/o/{quote(object_name, safe='')}")
        headers = {"Authorization": "Bearer " + await self._access_token()}
        pending = destination.with_name(destination.name + ".pending")
        async with self._client.stream("GET", url, params={"alt": "media"}, headers=headers) as response:
            if response.status_code == 404:
                return False
            response.raise_for_status()
            with pending.open("wb") as target:
                async for chunk in response.aiter_bytes():
                    target.write(chunk)
        pending.replace(destination)
        return True


# ---------- runtime ----------

def _now():
    return datetime.now(timezone.utc)


def _write_json(path: Path, data: dict):
    pending = path.with_name("." + path.name + ".pending")
    pending.write_text(json.dumps(data, indent=2), encoding="utf-8")
    pending.replace(path)


def _write_record(path: Path, record: ExecutionRecord):
    pending = path.with_suffix(".pending")
    pending.write_text(record.model_dump_json(indent=2), encoding="utf-8")
    pending.replace(path)


def _safe_segment(value: str) -> str:
    """GCS path segment from a caller ID; uniqueness comes from the token suffix."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", value).strip(".") or "_"
    return cleaned[:100]


UPLOAD_SCRIPT = """set -eu
cd /results
test -f exit_code || echo 255 > exit_code
if [ -f metrics.json ]; then gzip -1 metrics.json; fi
for f in summary.json metrics.json.gz stdout.log stderr.log exit_code; do
  if [ -f "$f" ]; then
    gcloud storage cp "$f" "gs://$ATLAS_BUCKET/$ATLAS_PREFIX/$f" --if-generation-match=0 --quiet
  fi
done
echo ATLAS_UPLOAD_OK
"""

K6_SCRIPT = """k6 run --quiet --out json=/results/metrics.json --summary-export /results/summary.json \\
  /scripts/script.js > /results/stdout.log 2> /results/stderr.log
echo $? > /results/exit_code
"""


class K8sK6Runtime:
    def __init__(self, settings: K8sRuntimeSettings, kube: KubeApi | None = None,
                 store: ArtifactStore | None = None):
        self.settings = settings
        self.kube = kube or InClusterKubeApi(settings.namespace, settings.api_timeout_seconds)
        self.store = store or GcsArtifactStore(settings.bucket)

    # ----- record helpers (same layout as K6Runtime) -----

    def record_directory(self, request: ExecutionInput) -> Path:
        key = hashlib.sha256(json.dumps([
            request.campaign_id, request.experiment_id, request.run_id,
        ]).encode()).hexdigest()
        return self.settings.state_dir.resolve() / key

    def read_record(self, request: ExecutionInput) -> ExecutionRecord | None:
        path = self.record_directory(request) / "record.json"
        if not path.exists():
            return None
        record = ExecutionRecord.model_validate_json(path.read_text(encoding="utf-8"))
        if record.request != request:
            raise ValueError("Stored execution does not match the submitted request")
        return record

    def needs_recovery(self, request: ExecutionInput) -> bool:
        operation = self.record_directory(request) / "operation.json"
        if not operation.exists():
            return False
        return not json.loads(operation.read_text(encoding="utf-8")).get("cleanup_complete", False)

    async def _api(self, call):
        return await asyncio.wait_for(call, self.settings.api_timeout_seconds)

    # ----- manifests -----

    def _labels(self, token, request):
        return {
            "app.kubernetes.io/managed-by": "atlas-harness",
            "atlas.io/role": "loadgen",
            "atlas.io/execution": token,
            "atlas.io/run-digest": self.record_directory(request).name[:16],
        }

    def _configmap(self, name, token, request, script):
        return {
            "apiVersion": "v1", "kind": "ConfigMap",
            "metadata": {"name": name, "namespace": self.settings.namespace,
                         "labels": self._labels(token, request)},
            "data": {"script.js": script},
        }

    def _job(self, name, token, request, prefix, deadline_seconds):
        s = self.settings
        labels = self._labels(token, request)
        resources = {
            "cpu": f"{int(s.cpu * 1000)}m", "memory": f"{s.memory_mb}Mi",
            "ephemeral-storage": f"{s.ephemeral_storage_mb}Mi",
        }
        uploader_resources = {"cpu": "250m", "memory": "512Mi", "ephemeral-storage": "100Mi"}
        hardened = {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}}
        env = [
            {"name": "ATLAS_BUCKET", "value": s.bucket},
            {"name": "ATLAS_PREFIX", "value": prefix},
            {"name": "CLOUDSDK_CORE_DISABLE_PROMPTS", "value": "1"},
        ]
        if s.gcp_project:
            env.append({"name": "CLOUDSDK_CORE_PROJECT", "value": s.gcp_project})
        return {
            "apiVersion": "batch/v1", "kind": "Job",
            "metadata": {"name": name, "namespace": s.namespace, "labels": labels},
            "spec": {
                "backoffLimit": 0,  # a retry is a new run with a new run_id, decided by the Coordinator
                "activeDeadlineSeconds": deadline_seconds,
                "ttlSecondsAfterFinished": s.ttl_seconds_after_finished,  # backstop if cleanup is missed
                "template": {
                    "metadata": {"labels": labels},
                    "spec": {
                        "restartPolicy": "Never",
                        "serviceAccountName": s.service_account,
                        "securityContext": {"seccompProfile": {"type": "RuntimeDefault"}},
                        # k6 runs first; its exit code is recorded, not propagated, so the
                        # uploader always runs and partial results still reach GCS.
                        "initContainers": [{
                            "name": "k6", "image": s.image,
                            "command": ["/bin/sh", "-c", K6_SCRIPT],
                            # Secret flow inputs: in the Job's environment, not in the script ConfigMap.
                            "env": [{"name": k, "value": v} for k, v in flow_environment(request).items()],
                            "resources": {"requests": resources, "limits": resources},
                            # The k6 image names its user ("k6"); runAsNonRoot needs a numeric UID.
                            "securityContext": {**hardened, "runAsNonRoot": True,
                                                "runAsUser": s.k6_uid, "runAsGroup": s.k6_uid},
                            "volumeMounts": [{"name": "script", "mountPath": "/scripts", "readOnly": True},
                                             {"name": "results", "mountPath": "/results"}],
                        }],
                        "containers": [{
                            "name": "upload", "image": s.uploader_image,
                            "command": ["/bin/sh", "-c", UPLOAD_SCRIPT],
                            "env": env,
                            "resources": {"requests": uploader_resources, "limits": uploader_resources},
                            "securityContext": hardened,
                            "volumeMounts": [{"name": "results", "mountPath": "/results"}],
                        }],
                        "volumes": [
                            {"name": "script", "configMap": {"name": name}},
                            {"name": "results", "emptyDir": {"sizeLimit": f"{s.ephemeral_storage_mb}Mi"}},
                        ],
                    },
                },
            },
        }

    # ----- run -----

    async def run(self, request: ExecutionInput) -> ExecutionRecord:
        """Run once; download artifacts and delete only this invocation's Job and ConfigMap.

        Existing run directories are rejected, not silently executed twice.
        The target deployment is never deleted here.
        """
        request = ExecutionInput.model_validate_json(request.model_dump_json())
        script = render_script(request)
        self._check_limits(request)
        directory = self.record_directory(request)
        directory.parent.mkdir(parents=True, exist_ok=True)
        directory.mkdir(mode=0o700)  # fail before any cluster change if this run already exists
        (directory / "script.js").write_text(script, encoding="utf-8")
        record_path = directory / "record.json"
        record = ExecutionRecord(request=request, status=ExecutionStatus.SUBMITTED, created_at=_now())
        _write_record(record_path, record)

        token = uuid.uuid4().hex
        name = "atlas-k6-" + token
        prefix = "/".join(part for part in (
            self.settings.artifact_prefix.strip("/"), _safe_segment(request.campaign_id), "runs",
            _safe_segment(request.run_id), token,
        ) if part)
        load_seconds = request.experiment_spec.load.total_duration_seconds
        job_deadline = int(load_seconds + self.settings.overhead_seconds)
        _write_json(directory / "operation.json", {
            "job_name": name, "namespace": self.settings.namespace, "token": token,
            "gcs_prefix": prefix, "bucket": self.settings.bucket, "image": self.settings.image,
        })

        status, reason, aborted_by, exit_code, cancelled = ExecutionStatus.FAILED, None, None, None, False

        async def execute():
            nonlocal record
            await self._api(self.kube.create("configmaps", self._configmap(name, token, request, script)))
            await self._api(self.kube.create("jobs", self._job(name, token, request, prefix, job_deadline)))
            record = record.model_copy(update={
                "status": ExecutionStatus.RUNNING, "started_at": _now(), "container_id": name,
            })
            _write_record(record_path, record)
            return await self._wait_for_job(name)

        try:
            # The Job deadline is enforced by Kubernetes; this local one is a backstop.
            outcome = await asyncio.wait_for(execute(), job_deadline + 60)
            status, reason, aborted_by, exit_code = await self._interpret(outcome, directory)
        except TimeoutError:
            status, aborted_by, reason = ExecutionStatus.TIMED_OUT, "TIMEOUT", "Execution deadline exceeded"
        except asyncio.CancelledError:
            cancelled = True
            status, aborted_by, reason = ExecutionStatus.CANCELLED, "TASK_CANCELLED", "Execution task cancelled"
        except Exception as exc:
            reason = f"Execution failed ({type(exc).__name__})"
        finally:
            try:
                await self._cleanup(name, directory)
            except Exception as exc:
                status = ExecutionStatus.FAILED
                reason = f"Cleanup failed ({type(exc).__name__}); inspect the retained run record"
            if cancelled or status != ExecutionStatus.SUCCEEDED:
                await self._fetch_artifacts(directory, prefix, quiet=True)  # keep partial output
            artifacts = self._artifacts(directory)
            if status == ExecutionStatus.SUCCEEDED and (not artifacts.summary or not artifacts.raw_metrics):
                status, reason = ExecutionStatus.FAILED, "k6 finished without the expected result files"
            record = record.model_copy(update={
                "status": status, "finished_at": _now(), "reason": reason,
                "result": RawExecutionResults(exit_code=exit_code, artifacts=artifacts, aborted_by=aborted_by,
                                              remote_artifacts=self._remote_artifacts(directory)),
            })
            record = ExecutionRecord.model_validate_json(record.model_dump_json())
            _write_record(record_path, record)
        if cancelled:
            raise asyncio.CancelledError
        return record

    async def _wait_for_job(self, name) -> dict:
        while True:
            job = await self._api(self.kube.get("jobs", name))
            if job is None:
                raise RuntimeError("The k6 Job disappeared before finishing")
            for condition in (job.get("status") or {}).get("conditions") or []:
                if condition.get("status") == "True" and condition.get("type") in {"Complete", "Failed"}:
                    return {"type": condition["type"], "reason": condition.get("reason")}
            await asyncio.sleep(self.settings.poll_interval_seconds)

    async def _interpret(self, outcome, directory):
        """Map the Job outcome and k6 exit code to an execution status (docs/design/execution.md §3)."""
        operation = json.loads((directory / "operation.json").read_text(encoding="utf-8"))
        if outcome["type"] == "Failed" and outcome.get("reason") == "DeadlineExceeded":
            return ExecutionStatus.TIMED_OUT, "Kubernetes Job deadline exceeded", "TIMEOUT", None
        uploaded = await self._fetch_artifacts(directory, operation["gcs_prefix"])
        if not uploaded:
            detail = await self._pod_failure(operation["job_name"])
            return ExecutionStatus.FAILED, f"k6 results were not uploaded ({detail})", None, None
        try:
            exit_code = int((directory / COMPLETION_FILE).read_text().strip())
        except ValueError:
            return ExecutionStatus.FAILED, "Unreadable k6 exit code", None, None
        if exit_code == 0:
            return ExecutionStatus.SUCCEEDED, None, None, 0
        if exit_code == THRESHOLD_EXIT_CODE:
            return ExecutionStatus.SUCCEEDED, "k6 thresholds aborted the run", "THRESHOLD", exit_code
        return ExecutionStatus.FAILED, f"k6 exited with code {exit_code}", None, exit_code

    async def _pod_failure(self, name) -> str:
        """A short, model-free description of why the Pod did not finish (image pull, scheduling...)."""
        try:
            pods = await self._api(self.kube.list("pods", f"job-name={name}"))
        except Exception:
            return "Pod status unavailable"
        for pod in pods:
            status = pod.get("status") or {}
            for container in (status.get("initContainerStatuses") or []) + (status.get("containerStatuses") or []):
                state = container.get("state") or {}
                for key in ("waiting", "terminated"):
                    if state.get(key) and state[key].get("reason") not in (None, "Completed"):
                        return f"{container.get('name')}: {state[key]['reason']}"
            if status.get("reason"):
                return status["reason"]
        return "no Pod information"

    async def _fetch_artifacts(self, directory, prefix, *, quiet=False) -> bool:
        """Download the uploaded files; True only when the completion file is present."""
        bucket = self.settings.bucket
        found = {}
        try:
            # The completion file is uploaded last, so check it first.
            if not await self.store.download(f"{prefix}/{COMPLETION_FILE}", directory / COMPLETION_FILE):
                complete = False
            else:
                complete = True
                found[COMPLETION_FILE] = f"gs://{bucket}/{prefix}/{COMPLETION_FILE}"
            for file in ARTIFACT_FILES:
                if await self.store.download(f"{prefix}/{file}", directory / file):
                    found[file] = f"gs://{bucket}/{prefix}/{file}"
        except Exception:
            if not quiet:
                raise
            complete = False
        if found:
            _write_json(directory / "gcs.json", found)
        return complete

    async def _cleanup(self, name, directory):
        if not NAME_PATTERN.fullmatch(name):
            raise ValueError("Invalid owned Job identity")
        await self._api(self.kube.delete("jobs", name))  # stops the load if it is still running
        await self._api(self.kube.delete("configmaps", name))
        operation = directory / "operation.json"
        if operation.exists():
            data = json.loads(operation.read_text(encoding="utf-8"))
            data["cleanup_complete"] = True
            _write_json(operation, data)

    @staticmethod
    def _artifact(path: Path):
        return str(path) if path.is_file() else None

    def _artifacts(self, directory):
        return ExecutionArtifacts(
            script=self._artifact(directory / "script.js"),
            summary=self._artifact(directory / "summary.json"),
            raw_metrics=self._artifact(directory / "metrics.json.gz"),
            stdout=self._artifact(directory / "stdout.log"),
            stderr=self._artifact(directory / "stderr.log"),
        )

    @staticmethod
    def _remote_artifacts(directory):
        """The gs:// copies recorded in gcs.json; None when nothing was uploaded.

        The script is not uploaded (it lives in the Job's ConfigMap and the run folder).
        """
        path = directory / "gcs.json"
        if not path.is_file():
            return None
        found = json.loads(path.read_text(encoding="utf-8"))
        remote = ExecutionArtifacts(
            summary=found.get("summary.json"), raw_metrics=found.get("metrics.json.gz"),
            stdout=found.get("stdout.log"), stderr=found.get("stderr.log"),
        )
        return remote if any(remote.model_dump().values()) else None

    # ----- recovery -----

    async def recover(self, request: ExecutionInput) -> ExecutionRecord:
        """Reconcile an interrupted run under the owning Executor's lock.

        Never restart load. Delete only the recorded Job/ConfigMap, keep any
        uploaded output, and fail an interrupted execution explicitly. Cleanup
        errors propagate so startup cannot claim recovery succeeded.
        """
        directory = self.record_directory(request)
        record = self.read_record(request)
        operation_path = directory / "operation.json"
        operation = json.loads(operation_path.read_text(encoding="utf-8")) if operation_path.exists() else None
        if operation and self.needs_recovery(request):
            await self._cleanup(operation["job_name"], directory)
        if record is None:
            record = ExecutionRecord(request=request, status=ExecutionStatus.SUBMITTED, created_at=_now())
        if record.status not in TERMINAL_STATUSES:
            if operation:
                await self._fetch_artifacts(directory, operation["gcs_prefix"], quiet=True)
            record = record.model_copy(update={
                "status": ExecutionStatus.FAILED, "finished_at": _now(),
                "reason": "Executor restarted; interrupted run was cleaned up and was not replayed",
                "result": RawExecutionResults(aborted_by="PROCESS_RESTART", artifacts=self._artifacts(directory),
                                              remote_artifacts=self._remote_artifacts(directory)),
            })
        record = ExecutionRecord.model_validate_json(record.model_dump_json())
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        _write_record(directory / "record.json", record)
        return record

    # ----- limits -----

    @staticmethod
    def _check_limits(request):
        load = request.experiment_spec.load
        campaign = request.campaign_spec
        if campaign.target.type == TargetType.ENDPOINT:
            check_endpoint_run(request)
        elif campaign.target.type != TargetType.DOCKER_IMAGE:
            raise ValueError("The Kubernetes runtime requires a provisioned Docker image or a running endpoint")
        else:
            endpoint = urlsplit(request.deployment.service_endpoint)
            host, service = endpoint.hostname or "", request.deployment.service_name
            # In-cluster DNS: "svc", "svc.<ns>", or "svc.<ns>.svc.cluster.local".
            if host != service and not host.startswith(service + "."):
                raise ValueError("Deployment endpoint differs from the service name")
            if campaign.target.port is None or endpoint.port != campaign.target.port:
                raise ValueError("Deployment endpoint differs from the approved port")
        if load.rate_rps > campaign.constraints.execution.max_rps:
            raise ValueError("Rate exceeds campaign limit")
        if load.total_duration_seconds > campaign.constraints.execution.max_experiment_duration_sec:
            raise ValueError("Duration exceeds campaign limit")
        if (campaign.objective.type.value == "performance_characterization"
                and load.rate_rps != campaign.workload.target_rps):
            raise ValueError("Rate differs from the approved characterization workload")


def describe_manifests(runtime: K8sK6Runtime, request: ExecutionInput) -> dict[str, Any]:
    """Render the Job and ConfigMap without contacting the cluster (debugging / kubectl apply --dry-run)."""
    token = "0" * 32
    name = "atlas-k6-" + token
    prefix = f"{runtime.settings.artifact_prefix}/{_safe_segment(request.campaign_id)}/runs/" \
             f"{_safe_segment(request.run_id)}/{token}"
    deadline = int(request.experiment_spec.load.total_duration_seconds + runtime.settings.overhead_seconds)
    return {
        "configmap": runtime._configmap(name, token, request, render_script(request)),
        "job": runtime._job(name, token, request, prefix, deadline),
    }
