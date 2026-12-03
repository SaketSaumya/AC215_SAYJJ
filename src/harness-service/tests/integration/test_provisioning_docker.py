"""Opt in with ATLAS_DOCKER_TESTS=1; creates only uniquely named test deployments."""

import asyncio
import importlib.util
import json
import os
from pathlib import Path
import uuid

import pytest

from atlas_agents.provisioning.agent import TemplateGenerator
from atlas_agents.provisioning.service import ProvisioningAgent
from atlas_harness.provisioning_worker.runtime import DockerCLI, probe_endpoint
from atlas_harness.provisioning_worker.worker import ProvisioningWorker, WorkerSettings

pytestmark = [
    pytest.mark.docker,
    pytest.mark.skipif(
        os.getenv("ATLAS_DOCKER_TESTS") != "1", reason="Set ATLAS_DOCKER_TESTS=1 for real Docker deployment"
    ),
]


def test_actual_deployment_resources_executor_network_retry_and_cleanup(tmp_path):
    root = Path(__file__).resolve().parents[4]
    spec = importlib.util.spec_from_file_location("demo_provisioning", root / "scripts/demo_provisioning.py")
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)

    async def scenario():
        image = os.getenv("ATLAS_TEST_IMAGE", "nginx:alpine")
        context = await demo.build_context(image, 80, "/", "smoke", uuid.uuid4().hex)
        cli = DockerCLI()
        worker = ProvisioningWorker(WorkerSettings(state_dir=tmp_path), cli)
        proposal = await ProvisioningAgent(TemplateGenerator()).propose(context)
        authorized = worker.authorize(context, proposal)
        result = None
        helper = "atlas-smoke-probe-" + uuid.uuid4().hex
        try:
            result = await worker.deploy(authorized)
            assert result.status.value == "READY", result.reason
            assert await probe_endpoint(result.host_endpoint, "/", 5)
            inspected = json.loads(await cli.run(["inspect", *result.container_ids], 10))[0]
            assert inspected["HostConfig"]["NanoCpus"] == 500_000_000
            assert inspected["HostConfig"]["Memory"] == 256 * 1024 * 1024
            # A separate container uses the same address the executor receives.
            body = await cli.run(
                [
                    "run",
                    "--rm",
                    "--name",
                    helper,
                    "--network",
                    "atlas-local",
                    "--entrypoint",
                    "wget",
                    image,
                    "-qO-",
                    result.service_endpoint + "/",
                ],
                30,
            )
            assert "Welcome to nginx" in body
            retried = await worker.deploy(authorized)
            assert retried.status.value == "READY"
            assert retried.container_ids == result.container_ids
            restarted = ProvisioningWorker(worker.settings, cli)
            assert restarted.get_status(context.campaign_id, context.deployment_id) == retried
        finally:
            # Also handle assertion/timeout failure without leaving a helper container behind.
            try:
                await cli.run(["rm", "--force", helper], 10)
            except Exception:
                pass
            removed = await worker.cleanup(context.campaign_id, context.deployment_id)
            assert removed is not None and removed.status.value == "DELETED", removed
        assert (await worker.cleanup(context.campaign_id, context.deployment_id)).status.value == "DELETED"
        remaining = await cli.run(
            ["ps", "--all", "--quiet", "--filter", f"label=com.docker.compose.project={result.project_name}"], 10
        )
        assert not remaining

    asyncio.run(scenario())


@pytest.fixture
def demo_module():
    root = Path(__file__).resolve().parents[4]
    spec = importlib.util.spec_from_file_location("demo_provisioning_cases", root / "scripts/demo_provisioning.py")
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    return demo


@pytest.mark.parametrize("case", ["missing_image", "http_404", "wrong_port"])
def test_real_startup_failures_are_reported_and_cleaned(tmp_path, demo_module, case):
    async def scenario():
        image = os.getenv("ATLAS_TEST_IMAGE", "nginx:alpine")
        if case == "missing_image":
            image = "nginx:atlas-nonexistent-" + uuid.uuid4().hex
        port = 81 if case == "wrong_port" else 80
        health = "/atlas-missing-" + uuid.uuid4().hex if case == "http_404" else None
        ctx = await demo_module.build_context(image, port, health, "failure-tests", uuid.uuid4().hex)
        worker = ProvisioningWorker(
            WorkerSettings(
                state_dir=tmp_path,
                readiness_timeout_seconds=2,
                command_timeout_seconds=30,
                poll_interval_seconds=0.1,
                probe_timeout_seconds=0.3,
            )
        )
        proposal = await ProvisioningAgent(TemplateGenerator()).propose(ctx)
        authorized = worker.authorize(ctx, proposal)
        try:
            result = await worker.deploy(authorized)
            assert result.status.value == "FAILED", result
            assert result.service_endpoint is None and result.host_endpoint is None
            if case == "missing_image":
                assert "manifest unknown" in result.reason or "not found" in result.reason, result.reason
                assert not result.container_ids
            else:
                assert "timed out" in result.reason
                assert result.container_ids
        finally:
            removed = await worker.cleanup(ctx.campaign_id, ctx.deployment_id)
            assert removed is not None and removed.status.value == "DELETED", removed
        remaining = await DockerCLI().run(
            ["ps", "--all", "--quiet", "--filter", f"label=com.docker.compose.project={removed.project_name}"], 10
        )
        assert not remaining

    asyncio.run(scenario())


@pytest.mark.parametrize("source", ["registry", "upload"])
def test_two_real_campaigns_have_isolated_ports_and_cleanup(tmp_path, demo_module, source):
    from atlas_contracts.provisioning import ServiceResources

    async def scenario():
        image = os.getenv("ATLAS_TEST_IMAGE", "nginx:alpine")
        deployment_id = uuid.uuid4().hex
        contexts = [
            await demo_module.build_context(image, 80, "/", campaign, deployment_id)
            for campaign in ("isolation-a", "isolation-b")
        ]
        if source == "upload":
            import hashlib
            from atlas_contracts.campaign import Upload

            path = tmp_path / "image.tar"
            await DockerCLI().run(["image", "save", "--output", str(path), image], 60)
            upload = Upload(kind="image_tar", path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            contexts = [
                ctx.model_copy(
                    update={
                        "campaign": ctx.campaign.model_copy(
                            update={"target": ctx.campaign.target.model_copy(update={"image": None, "upload": upload})}
                        )
                    }
                )
                for ctx in contexts
            ]
        contexts[1] = contexts[1].model_copy(update={"service": ServiceResources(cpu=0.25, memory_mb=128)})
        worker = ProvisioningWorker(WorkerSettings(state_dir=tmp_path))
        authorized = [
            worker.authorize(ctx, await ProvisioningAgent(TemplateGenerator()).propose(ctx)) for ctx in contexts
        ]
        try:
            first, second = await asyncio.gather(*(worker.deploy(item) for item in authorized))
            assert first.status.value == second.status.value == "READY"
            assert first.project_name != second.project_name
            assert first.service_endpoint != second.service_endpoint
            assert first.host_endpoint != second.host_endpoint
            actual = json.loads(await DockerCLI().run(["inspect", *second.container_ids], 10))[0]
            assert actual["HostConfig"]["NanoCpus"] == 250_000_000
            assert actual["HostConfig"]["Memory"] == 128 * 1024 * 1024
            assert (await worker.cleanup(contexts[0].campaign_id, deployment_id)).status.value == "DELETED"
            assert await probe_endpoint(second.host_endpoint, "/", 2)
            assert worker.get_status(contexts[1].campaign_id, deployment_id).status.value == "READY"
            if source == "upload":
                from atlas_contracts.compose import image_for_context

                assert not (
                    await DockerCLI().run(["image", "ls", "--quiet", image_for_context(contexts[0])], 10)
                ).strip()
                assert (await DockerCLI().run(["image", "ls", "--quiet", image_for_context(contexts[1])], 10)).strip()
        finally:
            for ctx in contexts:
                removed = await worker.cleanup(ctx.campaign_id, ctx.deployment_id)
                assert removed is not None and removed.status.value == "DELETED", removed

    asyncio.run(scenario())


def test_real_orphan_cleanup_protects_active_campaign_then_removes_stale_target(tmp_path, demo_module):
    import time
    from atlas_contracts.provisioning import OrphanCleanupRequest

    async def scenario():
        context = await demo_module.build_context("nginx:alpine", 80, "/", "orphan-test", uuid.uuid4().hex)
        worker = ProvisioningWorker(WorkerSettings(state_dir=tmp_path))
        authorized = worker.authorize(context, await ProvisioningAgent(TemplateGenerator()).propose(context))
        try:
            deployed = await worker.deploy(authorized)
            assert deployed.status.value == "READY", deployed.reason
            path = worker.store.directory(deployed.project_name) / "record.json"
            os.utime(path, (time.time() - 7200,) * 2)
            protected = await worker.cleanup_orphans(OrphanCleanupRequest(active_campaign_ids=[context.campaign_id]))
            assert protected.deleted == 0
            assert await probe_endpoint(deployed.host_endpoint, "/", 2)
            removed = await worker.cleanup_orphans(OrphanCleanupRequest(active_campaign_ids=[]))
            assert removed.deleted == 1 and removed.failed == 0
            assert worker.get_status(context.campaign_id, context.deployment_id).status.value == "DELETED"
        finally:
            result = await worker.cleanup(context.campaign_id, context.deployment_id)
            assert result is not None and result.status.value == "DELETED"

    asyncio.run(scenario())
