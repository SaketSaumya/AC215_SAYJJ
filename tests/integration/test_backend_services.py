"""Run the three FastAPI apps together in-process through the real HTTP gateway."""

import json
from contextlib import AsyncExitStack
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from shutil import copyfile
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx

from atlas_agents.api import app as agents_api
from atlas_agents.runtime.config import AgentSettings
from atlas_contracts.execution import ExecutionArtifacts, ExecutionRecord, RawExecutionResults
from atlas_coordinator.api.app import create_app
from atlas_coordinator.clients.gateway import ServiceGateway
from atlas_coordinator.clients.http import HttpServiceClient
from atlas_coordinator.config import Settings
from atlas_harness.api import app as harness_api
from atlas_harness.config import HarnessSettings


METRICS = (Path(__file__).resolve().parents[2]
           / "src/harness-service/tests/fixtures/cloud_run/metrics.json.gz")
TARGET = "https://sample.example.test"
FINDING = "Gemini reviewed the 100 measured requests."


class RecordedK6:
    """Replay the repository's 10 RPS, 10 second measurement at the runtime boundary."""

    def __init__(self, root):
        self.root = root
        self.records = {}

    def read_record(self, request):
        return self.records.get(request.run_id)

    def needs_recovery(self, request):
        return False

    async def run(self, request):
        path = self.root / request.run_id / METRICS.name
        path.parent.mkdir(parents=True)
        copyfile(METRICS, path)
        now = datetime.now(timezone.utc)
        record = ExecutionRecord(
            request=request,
            status="SUCCEEDED",
            created_at=now,
            started_at=now,
            finished_at=now,
            result=RawExecutionResults(exit_code=0, artifacts=ExecutionArtifacts(raw_metrics=str(path))),
        )
        self.records[request.run_id] = record
        return record


async def test_campaign_passes_policy_execution_evidence_and_gemini_analysis(tmp_path, monkeypatch):
    async def analyze(*, model, contents, config):
        experiment_id = json.loads(contents)["latest_evidence"]["experiment_id"]
        return SimpleNamespace(
            text=json.dumps({
                "feedback": {"findings": [FINDING], "hypotheses": [], "recommendations": []},
                "referenced_experiment_ids": [experiment_id],
                "uncertainties": [],
            }),
            usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=20),
        )

    generate = AsyncMock(side_effect=analyze)
    close_gemini = AsyncMock()
    sdk = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate), aclose=close_gemini))
    monkeypatch.setattr(agents_api, "gemini_client", lambda *_args, **_kwargs: sdk)
    monkeypatch.setenv("ATLAS_ALLOWED_ENDPOINTS", TARGET)
    probe = AsyncMock(return_value=True)
    monkeypatch.setattr(harness_api, "ExternalEndpoints", partial(harness_api.ExternalEndpoints, probe=probe))
    runtime = RecordedK6(tmp_path / "executor" / "runs")
    monkeypatch.setattr(harness_api, "build_runtime", lambda _settings, _root: runtime)

    agents = agents_api.create_app(AgentSettings(
        _env_file=None, request_understanding="rules", planning="rules", provisioning="template",
        analysis="gemini", analysis_mongo_url=None, planner_duration_seconds=10, planner_warmup_seconds=5,
    ))
    harness = harness_api.create_app(HarnessSettings(
        _env_file=None, runtime_dir=tmp_path, probe_endpoints=False,
        executor_backend="docker", provisioning_backend="compose",
    ))
    settings = Settings(
        _env_file=None, auth_mode="dev", store="memory", stub_services="", strict_contracts=True,
        workflow_enabled=False, readiness_poll_seconds=0, run_poll_seconds=0,
    )
    gateway = ServiceGateway(settings, http_clients={
        name: HttpServiceClient(f"http://{name}", transport=httpx.ASGITransport(app=service), backoff_seconds=0)
        for name, service in {"agents": agents, "harness": harness}.items()
    })
    coordinator = create_app(settings, gateway=gateway)
    runner = coordinator.state.runner

    async with AsyncExitStack() as stack:
        for app in (agents, harness, coordinator):
            await stack.enter_async_context(app.router.lifespan_context(app))
        client = await stack.enter_async_context(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=coordinator), base_url="http://coordinator",
        ))
        created = await client.post("/api/v1/campaigns", json={"spec": {
            "target": {"type": "endpoint", "url": TARGET, "health_path": "/healthz"},
            "specs": [{
                "objective": {"type": "performance_characterization"},
                "workload": {"method": "GET", "path": "/pizza", "target_rps": 10},
                "slo": {"p95_latency_ms": 300, "max_error_rate": 0.01},
            }],
        }})
        assert created.status_code == 202, created.text
        campaign_id = created.json()["id"]
        url = f"/api/v1/campaigns/{campaign_id}"
        await runner.run_until_idle(max_steps=25)
        review = (await client.get(url)).json()
        assert review["phase"] == "AWAITING_APPROVAL", review
        assert review["validation"]["status"] == "ACCEPTED"
        assert not runtime.records

        approved = await client.post(f"{url}/approve", json={"spec_version": review["spec_version"]})
        assert approved.status_code == 200, approved.text
        # Drive the Coordinator until it submits through the Harness API, then join the background executor.
        for _ in range(25):
            assert await runner.tick()
            experiments = (await client.get(f"{url}/experiments")).json()
            if experiments and experiments[0]["run_ids"]:
                break
        else:
            raise AssertionError(f"campaign did not submit a run: {(await client.get(url)).json()}")
        [experiment] = experiments
        [run_id] = experiment["run_ids"]
        run = await harness.state.executor.wait(run_id)
        assert run.status.value == "SUCCEEDED", run.reason
        await runner.run_until_idle(max_steps=25)

        report = await client.get(f"{url}/report")
        assert report.status_code == 200, report.text
        assert report.json()["status"] == "FINISHED"
        assert list(runtime.records) == [run_id]
        assert run.request.campaign_id == campaign_id
        assert run.request.deployment.service_endpoint == TARGET
        assert run.request.campaign_spec.workload.path == "/pizza"
        assert run.request.experiment_spec.load.rate_rps == 10
        probe.assert_awaited_once_with(TARGET, "/healthz", 5)

        [policy] = (await client.get(f"{url}/policy-decisions")).json()
        assert policy["status"] == "APPROVED" and policy["experiment_id"] == experiment["id"]
        [evidence] = (await client.get(f"{url}/evidence", params={"quality": "valid"})).json()
        assert evidence["experiment_id"] == experiment["id"] and evidence["run_id"] == run_id
        assert evidence["requests"] == 100 and evidence["achieved_rps"] == 10
        assert {result["status"] for result in evidence["slo_results"]} == {"PASS"}
        assert (await client.get(f"{url}/evidence", params={"quality": "invalid"})).json() == []

        generate.assert_awaited_once()
        model_input = json.loads(generate.await_args.kwargs["contents"])
        assert model_input["campaign_id"] == campaign_id
        assert model_input["latest_evidence"]["requests"] == 100
        [history] = (await client.get(f"{url}/history")).json()
        assert history["experiment_id"] == experiment["id"] and history["findings"] == [FINDING]
        [deployment] = (await client.get(f"{url}/deployments")).json()
        assert deployment["worker"]["status"] == "DELETED"

    close_gemini.assert_awaited_once()
