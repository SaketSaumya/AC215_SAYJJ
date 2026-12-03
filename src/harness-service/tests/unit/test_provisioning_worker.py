import asyncio
import json

import pytest
import yaml

from atlas_agents.provisioning.agent import TemplateGenerator
from atlas_agents.provisioning.service import ProvisioningAgent
from atlas_contracts.campaign import CampaignSpec
from atlas_contracts.compose import bundle_hash, deployment_names
from atlas_contracts.provisioning import ProvisioningContext, ServiceResources
from atlas_harness.provisioning_worker.runtime import CommandError, DockerCLI, probe_endpoint
from atlas_harness.provisioning_worker.worker import ProvisioningWorker, WorkerSettings


@pytest.fixture
def ctx():
    return ProvisioningContext(
        campaign_id="c",
        deployment_id="d",
        campaign=CampaignSpec.model_validate(
            {
                "target": {"type": "docker_image", "image": "nginx:alpine", "port": 80, "health_path": "/"},
                "objective": {"type": "performance_characterization"},
                "workload": {"method": "GET", "path": "/", "target_rps": 10},
                "constraints": {
                    "budget": {"max_experiments": 1, "max_total_runtime_sec": 60, "max_cost_usd": 1},
                    "execution": {"max_rps": 100, "max_concurrency": 10, "max_experiment_duration_sec": 30},
                },
            }
        ),
    )


class FakeDocker:
    def __init__(self, ctx):
        self.project, self.service = deployment_names(ctx)
        self.exists = False
        self.calls = []
        self.up_error = False
        self.rm_error = False
        self.foreign = False
        self.stopped = False

    async def run(self, args, timeout):
        self.calls.append(args)
        if "up" in args:
            self.exists = True
            if self.up_error:
                raise CommandError("image startup failed")
        if "rm" in args:
            if self.rm_error:
                raise CommandError("cannot remove container")
            self.exists = False
        if "ps" in args:
            return "container-1" if self.exists else ""
        if args[0] == "inspect":
            return json.dumps(
                [
                    {
                        "Id": "container-1",
                        "Config": {
                            "Labels": {
                                "atlas.managed": "true",
                                "atlas.deployment": self.project,
                                "com.docker.compose.project": "foreign" if self.foreign else self.project,
                                "com.docker.compose.service": self.service,
                            }
                        },
                        "State": {
                            "Running": not self.stopped,
                            "Status": "exited" if self.stopped else "running",
                            "ExitCode": 1,
                        },
                        "NetworkSettings": {"Ports": {"80/tcp": [{"HostPort": "45678"}]}},
                    }
                ]
            )
        return ""


async def healthy(endpoint, path, timeout):
    return True


def setup(tmp_path, ctx, **settings):
    runner = FakeDocker(ctx)
    worker = ProvisioningWorker(
        WorkerSettings(state_dir=tmp_path, readiness_timeout_seconds=0.05, poll_interval_seconds=0.005, **settings),
        runner,
        healthy,
    )
    proposal = asyncio.run(ProvisioningAgent(TemplateGenerator()).propose(ctx))
    return worker, runner, worker.authorize(ctx, proposal)


def test_deploy_retry_restart_status_and_idempotent_cleanup(tmp_path, ctx):
    worker, runner, authorized = setup(tmp_path, ctx)
    result = asyncio.run(worker.deploy(authorized))
    assert result.status.value == "READY"
    assert result.service_endpoint == f"http://{deployment_names(ctx)[1]}:80"
    assert result.host_endpoint == "http://127.0.0.1:45678"
    assert asyncio.run(worker.deploy(authorized)) == result
    restarted = ProvisioningWorker(worker.settings, runner, healthy)
    assert restarted.get_status("c", "d") == result
    removed = asyncio.run(restarted.cleanup("c", "d"))
    assert removed.status.value == "DELETED"
    calls = len(runner.calls)
    assert asyncio.run(restarted.cleanup("c", "d")) == removed
    assert len(runner.calls) == calls
    assert asyncio.run(restarted.cleanup("unknown", "unknown")) is None
    with pytest.raises(ValueError, match="cleaned up"):
        asyncio.run(restarted.deploy(authorized))
    assert not any("down" in call or "--remove-orphans" in call for call in runner.calls)


def test_worker_independently_rejects_forged_hash_and_manifest(tmp_path, ctx):
    worker, runner, authorized = setup(tmp_path, ctx)
    with pytest.raises(ValueError, match="hash"):
        asyncio.run(worker.deploy(authorized.model_copy(update={"bundle_sha256": "0" * 64})))
    doc = yaml.safe_load(authorized.compose_yaml)
    doc["services"][deployment_names(ctx)[1]]["privileged"] = True
    manifest = yaml.safe_dump(doc)
    forged = authorized.model_copy(update={"compose_yaml": manifest, "bundle_sha256": bundle_hash(manifest)})
    with pytest.raises(ValueError, match="configuration"):
        asyncio.run(worker.deploy(forged))
    assert runner.calls == []


def test_authorization_uses_original_context_and_local_resource_caps(tmp_path, ctx):
    worker, runner, _ = setup(tmp_path, ctx)
    proposal = asyncio.run(ProvisioningAgent(TemplateGenerator()).propose(ctx))
    with pytest.raises(ValueError, match="identity"):
        worker.authorize(ctx, proposal.model_copy(update={"deployment_id": "wrong"}))
    excessive = ctx.model_copy(update={"service": ServiceResources(cpu=5)})
    excessive_proposal = asyncio.run(ProvisioningAgent(TemplateGenerator()).propose(excessive))
    with pytest.raises(ValueError, match="limits"):
        worker.authorize(excessive, excessive_proposal)
    changed = ctx.model_copy(update={"service": ServiceResources(memory_mb=512)})
    with pytest.raises(ValueError, match="configuration"):
        worker.authorize(changed, proposal)
    assert runner.calls == []


def test_same_id_different_bundle_rejected(tmp_path, ctx):
    worker, _, authorized = setup(tmp_path, ctx)
    asyncio.run(worker.deploy(authorized))
    changed = ctx.model_copy(update={"service": ServiceResources(cpu=1)})
    proposal = asyncio.run(ProvisioningAgent(TemplateGenerator()).propose(changed))
    with pytest.raises(ValueError, match="another bundle"):
        asyncio.run(worker.deploy(worker.authorize(changed, proposal)))


@pytest.mark.parametrize("failure", ["apply", "readiness", "stopped"])
def test_failures_remain_cleanable(tmp_path, ctx, failure):
    worker, runner, authorized = setup(tmp_path, ctx)
    if failure == "apply":
        runner.up_error = True
    elif failure == "stopped":
        runner.stopped = True
    else:

        async def unhealthy(*args):
            return False

        worker.probe = unhealthy
    result = asyncio.run(worker.deploy(authorized))
    assert result.status.value == "FAILED" and result.reason
    assert result.container_ids == ["container-1"]
    assert result.service_endpoint is None
    assert asyncio.run(worker.cleanup("c", "d")).status.value == "DELETED"


def test_cleanup_failure_can_be_retried(tmp_path, ctx):
    worker, runner, authorized = setup(tmp_path, ctx)
    asyncio.run(worker.deploy(authorized))
    runner.rm_error = True
    assert asyncio.run(worker.cleanup("c", "d")).status.value == "FAILED"
    runner.rm_error = False
    assert asyncio.run(worker.cleanup("c", "d")).status.value == "DELETED"


def test_foreign_container_is_never_removed_or_reconciled(tmp_path, ctx):
    worker, runner, authorized = setup(tmp_path, ctx)
    runner.exists = True
    runner.foreign = True
    assert asyncio.run(worker.deploy(authorized)).status.value == "FAILED"
    assert asyncio.run(worker.cleanup("c", "d")).status.value == "FAILED"
    assert not any("up" in call or "rm" in call for call in runner.calls)


def test_network_probe_uses_executor_address(tmp_path, ctx):
    worker, _, authorized = setup(tmp_path, ctx, probe_mode="network")
    addresses = []

    async def probe(endpoint, path, timeout):
        addresses.append((endpoint, path))
        return True

    worker.probe = probe
    result = asyncio.run(worker.deploy(authorized))
    assert addresses == [(result.service_endpoint, "/")]


def test_lock_serializes_deployment_and_cleanup(tmp_path, ctx):
    worker, _, authorized = setup(tmp_path, ctx)

    async def scenario():
        started = asyncio.Event()
        proceed = asyncio.Event()

        async def probe(*args):
            started.set()
            await proceed.wait()
            return True

        worker.probe = probe
        deploy = asyncio.create_task(worker.deploy(authorized))
        await started.wait()
        cleanup = asyncio.create_task(worker.cleanup("c", "d"))
        await asyncio.sleep(0.01)
        assert not cleanup.done()
        proceed.set()
        assert (await deploy).status.value == "READY"
        assert (await cleanup).status.value == "DELETED"

    asyncio.run(scenario())


def test_cancelled_deploy_is_recorded_and_cleanable(tmp_path, ctx):
    worker, _, authorized = setup(tmp_path, ctx)

    async def scenario():
        started = asyncio.Event()

        async def probe(*args):
            started.set()
            await asyncio.sleep(100)

        worker.probe = probe
        task = asyncio.create_task(worker.deploy(authorized))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert worker.get_status("c", "d").status.value == "FAILED"
        assert (await worker.cleanup("c", "d")).status.value == "DELETED"

    asyncio.run(scenario())


def test_command_timeout_produces_failure(tmp_path, ctx):
    worker, runner, authorized = setup(tmp_path, ctx, command_timeout_seconds=0.01)

    async def stuck(args, timeout):
        await asyncio.sleep(10)

    runner.run = stuck
    result = asyncio.run(worker.deploy(authorized))
    assert result.status.value == "FAILED" and "timed out" in result.reason


def test_http_reachability_and_health_probe_against_real_local_server():
    async def scenario():
        async def serve(reader, writer):
            try:
                request = await reader.read(1024)
                if request:
                    status = b"503 Unavailable" if b"/bad " in request else b"200 OK"
                    writer.write(b"HTTP/1.1 " + status + b"\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                    await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        server = await asyncio.start_server(serve, "127.0.0.1", 0)
        async with server:
            port = server.sockets[0].getsockname()[1]
            endpoint = f"http://127.0.0.1:{port}"
            assert await probe_endpoint(endpoint, None, 1)
            assert await probe_endpoint(endpoint, "/", 1)
            assert not await probe_endpoint(endpoint, "/bad", 1)

    asyncio.run(scenario())


def test_transient_probe_timeout_is_retried(tmp_path, ctx):
    worker, _, authorized = setup(tmp_path, ctx, probe_timeout_seconds=0.005)
    attempts = []

    async def probe(*args):
        attempts.append(True)
        if len(attempts) == 1:
            await asyncio.sleep(1)
        return True

    worker.probe = probe
    assert asyncio.run(worker.deploy(authorized)).status.value == "READY"
    assert len(attempts) == 2


def test_docker_cli_kills_process_on_timeout(tmp_path, monkeypatch):
    import os
    import sys

    script = tmp_path / "docker"
    pid_file = tmp_path / "pid"
    script.write_text(
        f"#!{sys.executable}\nimport os,time\nfrom pathlib import Path\n"
        f"Path({str(pid_file)!r}).write_text(str(os.getpid()))\ntime.sleep(30)\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
    with pytest.raises(TimeoutError):
        asyncio.run(DockerCLI().run(["info"], 0.3))
    pid = int(pid_file.read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_crash_record_can_be_reconciled_by_new_worker(tmp_path, ctx):
    from atlas_harness.provisioning_worker.store import DeploymentRecord, atomic_write
    from atlas_contracts.provisioning import DeploymentStatus

    worker, runner, authorized = setup(tmp_path, ctx)
    project, _ = deployment_names(ctx)
    # Simulate a process dying after Docker created the target but before READY was persisted.
    atomic_write(worker.store.directory(project) / "compose.yaml", authorized.compose_yaml)
    worker.store.write(
        project, DeploymentRecord(authorized=authorized, result=worker._result(ctx, DeploymentStatus.DEPLOYING))
    )
    runner.exists = True
    restarted = ProvisioningWorker(worker.settings, runner, healthy)
    result = asyncio.run(restarted.deploy(authorized))
    assert result.status.value == "READY" and result.container_ids == ["container-1"]


def test_cleanup_still_works_after_operator_lowers_caps(tmp_path, ctx):
    worker, runner, authorized = setup(tmp_path, ctx)
    asyncio.run(worker.deploy(authorized))
    stricter = ProvisioningWorker(worker.settings.model_copy(update={"max_cpu": 0.1}), runner, healthy)
    assert asyncio.run(stricter.cleanup("c", "d")).status.value == "DELETED"


@pytest.mark.parametrize(
    "status,expected_fallback,expected_health",
    [
        (200, True, True),
        (404, True, False),
        (405, True, False),
        (503, False, False),
        (None, False, False),
    ],
)
def test_readiness_requires_http_and_distinguishes_health_path(status, expected_fallback, expected_health):
    async def scenario():
        methods = []

        async def serve(reader, writer):
            try:
                request = await reader.read(1024)
                methods.append(request.split(b" ", 1)[0])
                if status is not None:
                    writer.write(f"HTTP/1.1 {status} Test\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
                    await writer.drain()
                # None simulates a TCP forwarder accepting a connection but returning no HTTP.
            finally:
                writer.close()
                await writer.wait_closed()

        server = await asyncio.start_server(serve, "127.0.0.1", 0)
        async with server:
            endpoint = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            assert await probe_endpoint(endpoint, None, 1) is expected_fallback
            assert await probe_endpoint(endpoint, "/health", 1) is expected_health
        assert methods == [b"HEAD", b"GET"]

    asyncio.run(scenario())


@pytest.mark.parametrize("operation", ["deploy", "cleanup"])
def test_total_operation_deadline_bounds_multiple_slow_commands(tmp_path, ctx, operation):
    worker, docker, authorized = setup(tmp_path, ctx, deploy_timeout_seconds=0.02, cleanup_timeout_seconds=0.02)
    if operation == "cleanup":
        assert asyncio.run(worker.deploy(authorized)).status.value == "READY"
    original = docker.run

    async def slow(args, timeout):
        await asyncio.sleep(0.015)
        return await original(args, timeout)

    docker.run = slow
    result = asyncio.run(worker.deploy(authorized) if operation == "deploy" else worker.cleanup("c", "d"))
    assert result.status.value == "FAILED" and "timed out" in result.reason.lower()
    assert worker.get_status("c", "d").status.value == "FAILED"
    docker.run = original
    assert asyncio.run(worker.cleanup("c", "d")).status.value == "DELETED"


def test_cleanup_before_delayed_deploy_fences_the_id(tmp_path, ctx):
    worker, docker, authorized = setup(tmp_path, ctx)
    assert asyncio.run(worker.cleanup("c", "d")) is None
    with pytest.raises(ValueError, match="cleaned up"):
        asyncio.run(worker.deploy(authorized))
    assert docker.calls == []


def test_orphan_sweep_protects_active_and_recent_records(tmp_path, ctx):
    import os
    import time
    from atlas_contracts.provisioning import OrphanCleanupRequest

    worker, docker, authorized = setup(tmp_path, ctx)
    asyncio.run(worker.deploy(authorized))
    request = OrphanCleanupRequest(active_campaign_ids=[], older_than_seconds=300)
    assert asyncio.run(worker.cleanup_orphans(request)).deleted == 0
    path = worker.store.directory(deployment_names(ctx)[0]) / "record.json"
    os.utime(path, (time.time() - 600,) * 2)
    protected = request.model_copy(update={"active_campaign_ids": ["c"]})
    assert asyncio.run(worker.cleanup_orphans(protected)).deleted == 0
    assert docker.exists
    assert asyncio.run(worker.cleanup_orphans(request)).deleted == 1
    assert not docker.exists
    assert asyncio.run(worker.cleanup_orphans(request)).deleted == 0


def test_orphan_sweep_preserves_foreign_containers(tmp_path, ctx):
    import os
    import time
    from atlas_contracts.provisioning import OrphanCleanupRequest

    worker, docker, authorized = setup(tmp_path, ctx)
    asyncio.run(worker.deploy(authorized))
    docker.foreign = True
    path = worker.store.directory(deployment_names(ctx)[0]) / "record.json"
    os.utime(path, (time.time() - 600,) * 2)
    result = asyncio.run(worker.cleanup_orphans(OrphanCleanupRequest(active_campaign_ids=[], older_than_seconds=300)))
    assert result.deleted == 0 and result.failed == 1
    assert docker.exists and not any("rm" in call for call in docker.calls)


def test_orphan_age_is_rechecked_after_lock(tmp_path, ctx):
    import time

    worker, docker, authorized = setup(tmp_path, ctx)
    asyncio.run(worker.deploy(authorized))
    assert asyncio.run(worker.cleanup("c", "d", older_than=time.time() - 300)) is None
    assert docker.exists


@pytest.mark.parametrize("case", ["valid", "dummy", "tampered", "outside_root", "load_failure"])
def test_upload_validation_import_order_and_failure(tmp_path, ctx, image_archive, case):
    import hashlib
    from atlas_contracts.campaign import Upload
    from atlas_contracts.compose import image_for_context
    from atlas_contracts.image_archive import inspect_image_archive

    path = image_archive()
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    image_id = inspect_image_archive(path)
    if case == "dummy":
        path.write_bytes(b"not a docker image")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    upload = Upload(kind="image_tar", path=str(path), sha256="0" * 64 if case == "tampered" else digest)
    target = ctx.campaign.target.model_copy(update={"image": None, "upload": upload})
    ctx = ctx.model_copy(update={"campaign": ctx.campaign.model_copy(update={"target": target})})
    root = tmp_path / "other" if case == "outside_root" else tmp_path
    worker, runner, authorized = setup(tmp_path / "state", ctx, upload_root=root)
    original = runner.run

    async def run(args, timeout):
        result = await original(args, timeout)
        if args[:2] == ["image", "load"] and case == "load_failure":
            raise CommandError("Docker rejected image")
        if args[:2] in (["image", "inspect"], ["image", "ls"]):
            return image_id
        return result

    runner.run = run
    result = asyncio.run(worker.deploy(authorized))
    if case != "valid":
        assert result.status.value == "FAILED"
        assert not any("up" in call for call in runner.calls)
        if case != "load_failure":
            assert not any(call[:2] == ["image", "load"] for call in runner.calls)
    else:
        assert result.status.value == "READY", result.reason
        load = next(i for i, c in enumerate(runner.calls) if c[:2] == ["image", "load"])
        up = next(i for i, c in enumerate(runner.calls) if "up" in c)
        assert load < up and "never" in runner.calls[up]
        assert ["image", "inspect", "--format", "{{.Id}}", image_for_context(ctx)] in runner.calls
        assert asyncio.run(worker.cleanup(ctx.campaign_id, ctx.deployment_id)).status.value == "DELETED"
        assert ["image", "rm", image_for_context(ctx)] in runner.calls
    assert not list((tmp_path / "state").rglob("image-load.tar"))


@pytest.mark.parametrize("case", ["valid", "no_dockerfile", "clone_failure", "build_failure"])
def test_git_source_is_cloned_built_and_tagged_per_deployment(tmp_path, ctx, case):
    from atlas_contracts.campaign import GitSource
    from atlas_contracts.compose import image_for_context

    git = GitSource(url="https://github.com/org/app", ref="v1")
    target = ctx.campaign.target.model_copy(update={"image": None, "git": git})
    ctx = ctx.model_copy(update={"campaign": ctx.campaign.model_copy(update={"target": target})})
    worker, runner, authorized = setup(tmp_path / "state", ctx)
    fetched = []

    async def fetch(url, ref, dest, timeout):
        fetched.append((url, ref))
        if case == "clone_failure":
            raise CommandError("git fetch failed: repository not found")
        dest.mkdir(parents=True)
        if case != "no_dockerfile":
            (dest / "Dockerfile").write_text("FROM scratch\n")
        return "a" * 40

    worker.fetch_source = fetch
    original = runner.run

    async def run(args, timeout):
        result = await original(args, timeout)
        if args[0] == "build" and case == "build_failure":
            raise CommandError("Dockerfile step failed")
        if args[:2] in (["image", "inspect"], ["image", "ls"]):
            return "sha256:" + "b" * 64
        return result

    runner.run = run
    tag = image_for_context(ctx)
    assert tag.startswith("atlas-git/") and tag.endswith(":local")
    result = asyncio.run(worker.deploy(authorized))
    assert fetched == [("https://github.com/org/app", "v1")]
    if case != "valid":
        assert result.status.value == "FAILED"
        assert not any("up" in call for call in runner.calls)
        if case == "no_dockerfile":
            assert "no Dockerfile" in result.reason
    else:
        assert result.status.value == "READY", result.reason
        build = next(i for i, c in enumerate(runner.calls) if c[0] == "build")
        up = next(i for i, c in enumerate(runner.calls) if "up" in c)
        assert build < up and "never" in runner.calls[up] and tag in runner.calls[build]
        project = deployment_names(ctx)[0]
        assert (tmp_path / "state" / project / "source-commit").read_text() == "a" * 40
        assert asyncio.run(worker.cleanup(ctx.campaign_id, ctx.deployment_id)).status.value == "DELETED"
        assert ["image", "rm", tag] in runner.calls
    assert not list((tmp_path / "state").rglob("source"))  # the checkout never outlives the build


def test_git_source_off_the_host_allowlist_is_never_cloned(tmp_path, ctx):
    from atlas_contracts.campaign import GitSource

    git = GitSource(url="https://127.0.0.1.nip.io/org/app")  # as if it got past the Request Validator
    target = ctx.campaign.target.model_copy(update={"image": None, "git": git})
    ctx = ctx.model_copy(update={"campaign": ctx.campaign.model_copy(update={"target": target})})
    worker, runner, authorized = setup(tmp_path / "state", ctx)
    fetched = []

    async def fetch(url, ref, dest, timeout):
        fetched.append(url)
        return "a" * 40

    worker.fetch_source = fetch
    result = asyncio.run(worker.deploy(authorized))
    assert result.status.value == "FAILED" and "allowlisted Git host" in result.reason and fetched == []


def test_git_does_not_follow_redirects():
    from atlas_harness.provisioning_worker.runtime import _GIT_CONFIG

    assert "http.followRedirects=false" in _GIT_CONFIG


def test_probe_never_sends_a_health_check_off_the_origin(monkeypatch):
    import httpx

    async def must_not_send(*args, **kwargs):
        pytest.fail("a request was sent")

    monkeypatch.setattr(httpx.AsyncClient, "get", must_not_send)
    assert not asyncio.run(probe_endpoint("http://quickpizza:3333", "@127.0.0.1:9999/private", 1))


def test_fetch_git_rejects_non_https_and_reports_git_errors(tmp_path):
    from atlas_harness.provisioning_worker.runtime import fetch_git

    with pytest.raises(CommandError, match="git fetch failed"):
        asyncio.run(fetch_git(f"file://{tmp_path}/nowhere", None, tmp_path / "src", 30))
