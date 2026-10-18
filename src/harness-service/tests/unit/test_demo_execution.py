import asyncio
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from atlas_contracts.provisioning import DeploymentStatus
from atlas_contracts.execution import ExecutionRecord, ExecutionStatus, RawExecutionResults, ExecutionArtifacts
from atlas_contracts.planning import Critique, ProposeResult, StopResult, PlanningFailedResult
from atlas_agents.planning.service import ExperimentPlanningAgent


@pytest.fixture
def demo():
    path = Path(__file__).resolve().parents[4] / "scripts" / "demo_execution.py"
    spec = importlib.util.spec_from_file_location("demo_execution", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_raw_sample_check_excludes_warmup_and_failed_requests(demo, tmp_path):
    path = tmp_path / "metrics.json"
    samples = [{"type": "Metric", "metric": "http_reqs"}]
    for phase, status, value in [("warmup", "200", 3), ("measurement", "200", 2),
                                  ("measurement", "500", 1)]:
        samples.append({"type": "Point", "metric": "http_reqs",
                        "data": {"value": value, "tags": {"phase": phase, "status": status}}})
    path.write_text("\n".join(json.dumps(sample) for sample in samples))
    phases, successful = demo.count_requests(str(path))
    assert phases == {"warmup": 3, "measurement": 3}
    assert successful == 2


@pytest.fixture
def planned_proposal():
    return ProposeResult.model_validate({
        "proposal": {
            "load": {"rate_rps": 5, "duration_seconds": 3, "warmup_seconds": 1,
                     "pre_allocated_vus": 1, "max_vus": 2},
            "hypothesis": "A distinct model-generated experiment to verify proposal forwarding.",
        },
        "justification": {"rationale": "Use a short initial measurement within the demo limits."},
    })


@pytest.mark.parametrize("failure", ["success", "runtime", "readiness"])
def test_planning_proposal_reaches_executor_and_target_is_cleaned(
    demo, tmp_path, monkeypatch, execution_input, planned_proposal, failure,
):
    cleaned = []
    started = []
    planning_contexts = []

    class FakePlanningBackend:
        async def generate(self, context):
            planning_contexts.append(context)
            return planned_proposal

        async def review(self, context, decision):
            return Critique(verdict="PASS")

        async def revise(self, context, decision, critique):
            raise AssertionError("Proposal should already pass")

    class FakeCLI:
        async def run(self, args, timeout):
            return "[]"

    class FakeWorker:
        def __init__(self, settings):
            pass

        def authorize(self, context, proposal):
            self.context = context
            return context

        async def deploy(self, context):
            deployment = execution_input.deployment.model_dump()
            deployment.update(campaign_id=context.campaign_id, deployment_id=context.deployment_id)
            if failure == "readiness":
                deployment.update(status="FAILED", reason="not ready", service_endpoint=None, host_endpoint=None)
            return type(execution_input.deployment).model_validate(deployment)

        async def cleanup(self, campaign_id, deployment_id):
            cleaned.append((campaign_id, deployment_id))
            return SimpleNamespace(status=DeploymentStatus.DELETED)

    class FakeRuntime:
        def __init__(self, settings):
            self.records = {}

        async def run(self, request):
            started.append(request)
            if failure != "success":
                raise RuntimeError("simulated launch failure")
            path = tmp_path / "metrics.json"
            path.write_text(json.dumps({
                "type": "Point", "metric": "http_reqs",
                "data": {"value": 1, "tags": {"phase": "measurement", "status": "200"}},
            }) + "\n")
            now = datetime.now(timezone.utc)
            record = ExecutionRecord(
                request=request, status=ExecutionStatus.SUCCEEDED,
                created_at=now, started_at=now, finished_at=now,
                result=RawExecutionResults(exit_code=0, artifacts=ExecutionArtifacts(raw_metrics=str(path))),
            )
            self.records[request.run_id] = record
            return record

        def read_record(self, request):
            return self.records.get(request.run_id)

        def needs_recovery(self, request):
            return False

        async def recover(self, request):
            raise AssertionError("No runtime work was launched")

    async def verified(*args):
        pass

    monkeypatch.setattr(demo, "DockerCLI", FakeCLI)
    monkeypatch.setattr(demo, "ProvisioningWorker", FakeWorker)
    monkeypatch.setattr(demo, "K6Runtime", FakeRuntime)
    monkeypatch.setattr(demo, "verify_target", verified)
    planner = ExperimentPlanningAgent(FakePlanningBackend())
    assert asyncio.run(demo.run(tmp_path, planner=planner)) == (0 if failure == "success" else 1)
    assert len(planning_contexts) == 1
    assert planning_contexts[0].remaining_budget.experiments == 1
    saved = json.loads(next(tmp_path.glob("planning/*/result.json")).read_text())
    assert saved == planned_proposal.model_dump(mode="json")
    assert len(cleaned) == 1
    if failure in {"runtime", "success"}:
        assert started[0].campaign_id == cleaned[0][0]
        assert started[0].deployment.deployment_id == cleaned[0][1]
        assert started[0].experiment_spec == planned_proposal.proposal
        assert planning_contexts[0].campaign_spec == started[0].campaign_spec
    else:
        assert started == []


@pytest.mark.parametrize("outcome,expected_code", [("STOP", 0), ("FAILED", 1), ("EXCEPTION", 1)])
def test_no_deployment_or_execution_without_planner_proposal(demo, tmp_path, monkeypatch, outcome, expected_code):
    class FakeCLI:
        async def run(self, args, timeout):
            assert args[0:2] == ["image", "inspect"]
            return "[]"

    class Forbidden:
        def __init__(self, *args, **kwargs):
            raise AssertionError("No worker/runtime should be created")

    class FakePlanner:
        async def plan(self, context):
            if outcome == "EXCEPTION":
                raise RuntimeError("simulated model setup failure")
            if outcome == "STOP":
                return StopResult(reason="INSUFFICIENT_INFORMATION",
                                  justification={"rationale": "Need more information."})
            return PlanningFailedResult(reason="MODEL_ERROR", message="Model call failed")

    monkeypatch.setattr(demo, "DockerCLI", FakeCLI)
    monkeypatch.setattr(demo, "ProvisioningWorker", Forbidden)
    monkeypatch.setattr(demo, "K6Runtime", Forbidden)
    assert asyncio.run(demo.run(tmp_path, planner=FakePlanner())) == expected_code


@pytest.mark.parametrize("change", [{"rate_rps": 6}, {"duration_seconds": 11}, {"max_vus": 3}])
def test_local_demo_does_not_clamp_or_deploy_over_limit_proposal(
    demo, tmp_path, monkeypatch, planned_proposal, change,
):
    data = planned_proposal.model_dump()
    data["proposal"]["load"].update(change)
    decision = ProposeResult.model_validate(data)

    class FakeCLI:
        async def run(self, args, timeout):
            return "[]"

    class FakePlanner:
        async def plan(self, context):
            return decision

    class Forbidden:
        def __init__(self, *args, **kwargs):
            raise AssertionError("Rejected proposal must not deploy")

    monkeypatch.setattr(demo, "DockerCLI", FakeCLI)
    monkeypatch.setattr(demo, "ProvisioningWorker", Forbidden)
    assert asyncio.run(demo.run(tmp_path, planner=FakePlanner())) == 1
    saved = json.loads(next(tmp_path.glob("planning/*/result.json")).read_text())
    assert saved["proposal"]["load"] == decision.proposal.load.model_dump()
