"""Request Understanding output goes straight into the Request Validator.

Needs both services on the path:
PYTHONPATH=shared/contracts:src/agents-service:src/harness-service
"""

import asyncio

from atlas_contracts.request import CampaignRequest, IssueCode, UnderstandingStatus, ValidationStatus
from atlas_agents.request_understanding.service import RequestUnderstandingAgent
from atlas_harness.request_validator.validator import RequestValidator


class FakeLLM:
    def __init__(self, output):
        self.output = output

    async def extract(self, prompt):
        return self.output


QUICKPIZZA = {"type": "endpoint", "url": "http://quickpizza:3333"}


def campaign(objective, **workload):
    spec = {"objective": {"type": objective}, "workload": {"method": "GET", "path": "/", **workload}}
    if objective == "capacity_estimation":
        spec["slo"] = {"p99_latency_ms": 200}
    return spec


def understand_then_validate(llm_output):
    request = CampaignRequest(request_id="r1", user_id="u1", session_id="s1", intent="test it")
    understood = asyncio.run(RequestUnderstandingAgent(FakeLLM(llm_output)).understand(request))
    assert understood.status is UnderstandingStatus.RESOLVED
    return RequestValidator().validate("r1", "u1", understood.specs, understood.total_budget_usd)


def test_one_dollar_single_campaign_is_accepted():
    r = understand_then_validate({"target": QUICKPIZZA, "specs": [campaign("capacity_estimation")],
                                  "total_budget_usd": 1})
    assert r.status is ValidationStatus.ACCEPTED, r.issues


def test_default_budget_single_campaign_is_accepted():
    r = understand_then_validate({"target": QUICKPIZZA, "specs": [campaign("capacity_estimation")]})
    assert r.status is ValidationStatus.ACCEPTED, r.issues


def test_split_budget_over_several_campaigns_is_accepted():
    specs = [campaign("performance_characterization", target_rps=10),
             campaign("performance_characterization", target_rps=2000),
             campaign("capacity_estimation")]
    r = understand_then_validate({"target": QUICKPIZZA, "specs": specs, "total_budget_usd": 1})
    assert r.status is ValidationStatus.ACCEPTED, r.issues


def test_budget_below_one_experiment_is_reported_by_the_validator():
    r = understand_then_validate({"target": QUICKPIZZA, "specs": [campaign("capacity_estimation")],
                                  "total_budget_usd": 0.1})
    assert r.status is ValidationStatus.BLOCKED
    assert {i.code for i in r.issues} == {IssueCode.BUDGET_INFEASIBLE}


def test_campaign_budgets_without_a_total_are_accepted():
    four_dollars = {**campaign("capacity_estimation"), "constraints": {"budget": {"max_cost_usd": 4}}}
    r = understand_then_validate({"target": QUICKPIZZA, "specs": [four_dollars, four_dollars]})
    assert r.status is ValidationStatus.ACCEPTED, r.issues


def test_stub_output_is_accepted():
    from atlas_agents.request_understanding.stub import StubRequestUnderstandingAgent

    request = CampaignRequest(request_id="r1", user_id="u1", session_id="s1", intent="anything")
    understood = asyncio.run(StubRequestUnderstandingAgent().understand(request))
    r = RequestValidator().validate("r1", "u1", understood.specs, understood.total_budget_usd)
    assert r.status is ValidationStatus.ACCEPTED, r.issues


def test_agent_and_validator_share_one_cost_rate():
    from atlas_contracts import request
    from atlas_agents.request_understanding import service
    from atlas_harness.request_validator import validator

    assert service.COST_PER_SECOND_USD is request.COST_PER_SECOND_USD
    assert validator.COST_PER_SECOND_USD is request.COST_PER_SECOND_USD


def test_demo_interactive_mode_stops_cleanly_at_end_of_input(monkeypatch):
    # scripts/demo_request.py drives both components; Ctrl-D must end it without a traceback.
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import demo_request

    def end_of_input(prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", end_of_input)
    asyncio.run(demo_request.run(RequestUnderstandingAgent(FakeLLM({})), interactive=True))


def test_10k_and_100k_rps_points_at_target_rps():
    # The example from the meeting: the platform cap is 10,000 RPS, so the 100k campaign is blocked
    # on the value the user gave, not on the max_rps default the agent derived from it.
    specs = [campaign("performance_characterization", target_rps=10_000),
             campaign("performance_characterization", target_rps=100_000)]
    r = understand_then_validate({"target": QUICKPIZZA, "specs": specs})
    assert r.status is ValidationStatus.BLOCKED
    assert [(i.field, i.code) for i in r.issues] == [("specs[1].workload.target_rps", IssueCode.LIMIT_EXCEEDS_PLATFORM)]


def test_uploaded_image_tar_flows_from_agent_to_validator(tmp_path):
    import io
    import tarfile
    path = tmp_path / "image.tar"
    with tarfile.open(path, "w") as tar:  # the shape `docker save` produces
        info = tarfile.TarInfo("manifest.json")
        info.size = 2
        tar.addfile(info, io.BytesIO(b"[]"))

    request = CampaignRequest(request_id="r1", user_id="u1", session_id="s1",
                              upload={"kind": "image_tar", "path": str(path)},  # set by the Coordinator
                              spec={"target": {"type": "docker_image", "port": 8080},
                                    "specs": [campaign("capacity_estimation")]})
    understood = asyncio.run(RequestUnderstandingAgent(FakeLLM({})).understand(request))
    r = RequestValidator().validate("r1", "u1", understood.specs, understood.total_budget_usd)
    assert r.status is ValidationStatus.ACCEPTED, r.issues
