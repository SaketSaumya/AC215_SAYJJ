"""Real service HTTP contracts and Docker, with an explicit offline manifest generator."""

import os
from datetime import timedelta

import httpx
import pytest

from atlas_coordinator.api.app import create_app
from atlas_coordinator.clients.http import HttpServiceClient, ServiceCallError
from atlas_coordinator.config import Settings
from atlas_coordinator.util import utcnow

pytestmark = [
    pytest.mark.docker,
    pytest.mark.skipif(
        os.getenv("ATLAS_DOCKER_TESTS") != "1", reason="Set ATLAS_DOCKER_TESTS=1 for real Docker deployment"
    ),
]


@pytest.mark.parametrize("source", ["registry", "upload"])
async def test_real_services_recover_lost_deploy_reply_and_stop(tmp_path, source):
    from atlas_agents.api.app import create_app as agents_app
    from atlas_agents.runtime.config import AgentSettings
    from atlas_harness.api.app import create_app as harness_app
    from atlas_harness.config import HarnessSettings

    agents = agents_app(AgentSettings(request_understanding="rules", provisioning="template", _env_file=None))
    harness = harness_app(
        HarnessSettings(runtime_dir=tmp_path, probe_mode="host", probe_endpoints=False, _env_file=None)
    )
    app = create_app(
        Settings(
            stub_services="",
            workflow_enabled=False,
            store="memory",
            readiness_poll_seconds=0,
            run_poll_seconds=0,
            upload_root=str(tmp_path / "uploads"),
            _env_file=None,
        )
    )
    gateway, runner = app.state.gateway, app.state.runner
    await gateway.aclose()
    gateway._http = {
        name: HttpServiceClient("http://" + name, transport=httpx.ASGITransport(app=service))
        for name, service in {"agents": agents, "harness": harness}.items()
    }
    original = gateway.call
    lost = []

    async def call(name, *args, **kwargs):
        if name == "deploy":
            saved = await app.state.store.get(kwargs["campaign_id"])
            assert saved.round.authorized_provisioning == args[0].model_dump(mode="json")
            assert saved.round.deployment_created
        result = await original(name, *args, **kwargs)
        if name == "deploy" and not lost:
            lost.append(result)
            raise ServiceCallError("deploy", "response lost after real Docker deployment", retryable=True)
        return result

    gateway.call = call
    campaign_id = None
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://coordinator") as client:
        try:
            extra = {}
            target = {"type": "docker_image", "image": "nginx:alpine", "port": 80, "health_path": "/"}
            if source == "upload":
                from atlas_harness.provisioning_worker.runtime import DockerCLI

                archive = tmp_path / "nginx.tar"
                await DockerCLI().run(["image", "save", "--output", str(archive), "nginx:alpine"], 60)
                uploaded = await client.post("/api/v1/uploads", content=archive.read_bytes())
                assert uploaded.status_code == 201, uploaded.text
                extra["upload_id"] = uploaded.json()["upload_id"]
                target.pop("image")
            response = await client.post(
                "/api/v1/campaigns",
                json={
                    **extra,
                    "spec": {
                        "target": target,
                        "specs": [
                            {
                                "objective": {"type": "capacity_estimation"},
                                "slo": {"p95_latency_ms": 300, "max_error_rate": 0.01},
                                "workload": {"method": "GET", "path": "/"},
                                "constraints": {
                                    "budget": {"max_experiments": 2, "max_total_runtime_sec": 120, "max_cost_usd": 1},
                                    "execution": {
                                        "max_rps": 100,
                                        "max_concurrency": 100,
                                        "max_experiment_duration_sec": 60,
                                    },
                                },
                            }
                        ],
                    },
                },
            )
            assert response.status_code == 202, response.text
            campaign_id = response.json()["id"]
            path = f"/api/v1/campaigns/{campaign_id}"
            await runner.run_until_idle()
            detail = (await client.get(path)).json()
            assert detail["phase"] == "AWAITING_APPROVAL", detail
            await client.post(path + "/approve", json={"spec_version": detail["spec_version"]})
            await runner.run_until_idle()
            assert lost and lost[0].status.value == "READY"
            later = utcnow() + timedelta(seconds=30)
            runner.clock = runner.engine.clock = lambda: later
            for _ in range(10):
                await runner.tick()
                record = await app.state.store.get(campaign_id)
                if record.phase.value == "EXECUTING":
                    break
            assert record.phase.value == "EXECUTING"
            assert record.round.deployment_id == lost[0].deployment_id
            async with httpx.AsyncClient() as probe:
                assert (await probe.get(record.round.host_endpoint, timeout=5)).status_code == 200
            await client.post(path + "/stop", json={"reason": "integration test complete"})
            await runner.run_until_idle()
            assert (await client.get(path)).json()["status"] == "CANCELLED"
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=harness), base_url="http://harness"
            ) as check:
                result = await check.get(f"/internal/v1/deployments/{campaign_id}/{lost[0].deployment_id}")
                assert result.json()["status"] == "DELETED"
        finally:
            if campaign_id:
                record = await app.state.store.get(campaign_id)
                rounds = [*record.rounds, *([record.round] if record.round else [])]
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=harness), base_url="http://harness"
                ) as cleanup:
                    for rnd in rounds:
                        result = await cleanup.delete(f"/internal/v1/deployments/{campaign_id}/{rnd.deployment_id}")
                        assert result.json()["status"] == "DELETED"
            await gateway.aclose()
            await app.state.store.close()
            await app.state.documents.close()
