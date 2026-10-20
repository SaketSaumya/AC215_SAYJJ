"""Deterministic stand-ins used when Gemini is not configured (atlas_agents.runtime.rules)."""

import asyncio

import pytest

from atlas_contracts.planning import PlanningContext
from atlas_contracts.request import CampaignRequest, UnderstandingStatus

from atlas_agents.request_understanding.service import RequestUnderstandingAgent
from atlas_agents.analysis.basic import analyze
from atlas_agents.runtime.rules import RuleBasedExtractor, RuleBasedPlanningBackend

SPEC = {
    "target": {"type": "docker_image", "image": "ghcr.io/grafana/quickpizza-local:latest", "port": 3333},
    "objective": {"type": "capacity_estimation"},
    "slo": {"p95_latency_ms": 300, "max_error_rate": 0.01},
    "workload": {"method": "GET", "path": "/"},
    "constraints": {
        "budget": {"max_experiments": 10, "max_total_runtime_sec": 3600, "max_cost_usd": 5},
        "execution": {"max_rps": 1000, "max_concurrency": 100, "max_experiment_duration_sec": 300},
    },
}
LOAD = {"rate_rps": 1, "duration_seconds": 20, "warmup_seconds": 5, "pre_allocated_vus": 5, "max_vus": 100}


def _context(history=(), experiments=5):
    return PlanningContext(
        campaign_id="c1",
        campaign_spec=SPEC,
        iteration=len(history) + 1,
        remaining_budget={"experiments": experiments, "runtime_seconds": 1000, "cost_usd": 3},
        history=list(history),
    )


def _measured(rate, passed, status="FINISHED", n=1):
    return {
        "experiment_id": f"e{n}",
        "iteration": n,
        "status": status,
        "proposal": {"load": {**LOAD, "rate_rps": rate}, "hypothesis": "h"},
        "quality": "VALID" if status == "FINISHED" else None,
        "offered_rps": float(rate) if status == "FINISHED" else None,
        "slo_passed": passed if status == "FINISHED" else None,
    }


def test_extractor_feeds_remis_service_questions_then_resolution():
    agent = RequestUnderstandingAgent(RuleBasedExtractor())
    first = asyncio.run(
        agent.understand(
            CampaignRequest(request_id="r1", user_id="u", session_id="s", intent="Find the capacity of quickpizza")
        )
    )
    assert first.status == UnderstandingStatus.INCOMPLETE and first.clarification_questions
    answer = "GET /api/quotes, p95 under 250 ms"
    second = asyncio.run(
        agent.understand(
            CampaignRequest(request_id="r2", user_id="u", session_id="s", intent=answer, draft=first.draft)
        )
    )
    assert second.status == UnderstandingStatus.RESOLVED
    spec = second.specs[0]
    assert spec.target.image.endswith("quickpizza-local:latest") and spec.target.port == 3333
    assert spec.slo.p95_latency_ms == 250 and spec.workload.path == "/api/quotes"


def test_extractor_reads_characterization_rates_and_ports():
    prompt = "Draft: {}\n<user_message>Test remi/shop:2024 on port 8080 at 40 rps</user_message>"
    out = asyncio.run(RuleBasedExtractor().extract(prompt))
    assert out["target"] == {"type": "docker_image", "image": "remi/shop:2024", "port": 8080}
    assert out["specs"][0]["objective"]["type"] == "performance_characterization"
    assert out["specs"][0]["workload"]["target_rps"] == 40


@pytest.mark.parametrize(
    "history, expected",
    [
        ([], ("PROPOSE", 50)),
        ([_measured(50, True)], ("PROPOSE", 100)),
        ([_measured(400, True), _measured(800, False, n=2)], ("PROPOSE", 600)),
        ([_measured(300, True), _measured(320, False, n=2)], ("STOP", "OBJECTIVE_REACHED")),
        ([_measured(1, True), _measured(2, False, n=2)], ("STOP", "OBJECTIVE_REACHED")),  # whole-number resolution
        ([_measured(1, False)], ("STOP", "NO_FEASIBLE_EXPERIMENT")),
        ([_measured(800, True)], ("PROPOSE", 1000)),  # capped at max_rps
        ([_measured(1000, True)], ("STOP", "NO_FEASIBLE_EXPERIMENT")),
    ],
)
def test_planner_bisects_over_the_history(history, expected):
    decision = asyncio.run(RuleBasedPlanningBackend().generate(_context(history)))
    if expected[0] == "PROPOSE":
        assert decision.type == "PROPOSE" and decision.proposal.load.rate_rps == expected[1]
    else:
        assert decision.type == "STOP" and decision.reason == expected[1]


def test_planner_never_repeats_a_rejected_rate_and_respects_the_budget():
    rejected = _measured(50, None, status="REJECTED")
    decision = asyncio.run(RuleBasedPlanningBackend().generate(_context([rejected])))
    assert decision.proposal.load.rate_rps != 50
    assert asyncio.run(RuleBasedPlanningBackend().generate(_context(experiments=0))).type == "STOP"


def test_planner_stops_when_the_service_rejects_the_request_itself():
    wrong_path = {**_measured(50, False), "status_codes": {"404": 1000}}
    decision = asyncio.run(RuleBasedPlanningBackend().generate(_context([wrong_path])))
    assert decision.type == "STOP" and decision.reason == "INSUFFICIENT_INFORMATION"
    assert "HTTP 404" in decision.justification.rationale and "the path" in decision.justification.rationale
    overloaded = {**_measured(50, False), "status_codes": {"429": 600, "503": 300, "200": 100}}  # load effects
    assert asyncio.run(RuleBasedPlanningBackend().generate(_context([overloaded]))).type == "PROPOSE"


def test_analysis_names_a_rejected_request():
    reply = analyze(
        {
            "campaign_spec": {"workload": {"method": "GET", "path": "/api/items"}},
            "latest_evidence": {"offered_rps": 50, "achieved_rps": 50, "status_codes": {"404": 1000}},
        }
    )
    feedback = reply["feedback"]
    assert "GET /api/items with HTTP 404" in feedback["findings"][0]
    assert feedback["recommendations"] == ["Check the path against the service's API, then start a new test."]


def test_analysis_handles_unevaluated_slo_without_claiming_success():
    reply = analyze(
        {
            "latest_evidence": {
                "offered_rps": 10,
                "achieved_rps": 10,
                "quality": {"status": "PARTIAL"},
                "slo_results": [
                    {"slo": "p95_latency_ms", "limit": 300, "observed": None, "status": "NOT_EVALUATED"},
                    {"slo": "max_error_rate", "limit": 0.01, "observed": 0, "status": "PASS"},
                ],
            }
        }
    )
    findings = reply["feedback"]["findings"]
    assert "not fully evaluated" in findings[0]
    assert any("p95_latency_ms: not evaluated" in finding for finding in findings)
    assert not any("within its SLO" in finding for finding in findings)


@pytest.mark.parametrize("quality,achieved", [("PARTIAL", 10), ("VALID", 8)])
def test_analysis_preserves_mainline_incomplete_delivery_guard(quality, achieved):
    # A passing numerical SLO does not establish performance at the requested
    # rate if delivery or measurement quality is incomplete.
    reply = analyze(
        {
            "latest_evidence": {
                "offered_rps": 10,
                "achieved_rps": achieved,
                "quality": {"status": quality},
                "slo_results": [{"slo": "p95_latency_ms", "limit": 300, "observed": 20, "status": "PASS"}],
            }
        }
    )
    finding = reply["feedback"]["findings"][0]
    assert "Incomplete evidence does not establish performance" in finding
    assert "within its SLO" not in finding


def test_analysis_valid_evidence_with_unknown_slo_is_not_a_pass():
    reply = analyze(
        {
            "latest_evidence": {
                "offered_rps": 10,
                "achieved_rps": 10,
                "quality": {"status": "VALID"},
                "slo_results": [{"slo": "p95_latency_ms", "limit": 300, "observed": None, "status": "NOT_EVALUATED"}],
            }
        }
    )
    assert "not fully evaluated" in reply["feedback"]["findings"][0]
