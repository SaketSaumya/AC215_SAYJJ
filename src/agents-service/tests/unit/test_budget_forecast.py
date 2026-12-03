"""Budget analysis and forecast (atlas_agents.planning.forecast) and its use by the rule-based planner."""

import asyncio

import pytest

from atlas_contracts.planning import PlanningContext

from atlas_agents.planning.forecast import forecast_budget
from atlas_agents.runtime.rules import RuleBasedPlanningBackend

SPEC = {
    "target": {"type": "docker_image", "image": "ghcr.io/grafana/quickpizza-local:latest", "port": 3333},
    "objective": {"type": "capacity_estimation"},
    "slo": {"p95_latency_ms": 300, "max_error_rate": 0.01},
    "workload": {"method": "GET", "path": "/"},
    "constraints": {
        "budget": {"max_experiments": 20, "max_total_runtime_sec": 3600, "max_cost_usd": 5},
        "execution": {"max_rps": 1000, "max_concurrency": 100, "max_experiment_duration_sec": 300},
    },
}
LOAD = {"rate_rps": 1, "duration_seconds": 20, "warmup_seconds": 5, "pre_allocated_vus": 5, "max_vus": 100}
PLENTY = {"experiments": 20, "runtime_seconds": 3600, "cost_usd": 5}


def _context(history=(), remaining=PLENTY, objective="capacity_estimation"):
    spec = {**SPEC, "objective": {"type": objective}}
    if objective == "performance_characterization":
        spec["workload"] = {**SPEC["workload"], "target_rps": 200}
    return PlanningContext(
        campaign_id="c1", campaign_spec=spec, iteration=len(history) + 1, remaining_budget=remaining,
        history=list(history),
    )


def _measured(rate, passed, n=1):
    return {
        "experiment_id": f"e{n}", "iteration": n, "status": "FINISHED",
        "proposal": {"load": {**LOAD, "rate_rps": rate}, "hypothesis": "h"},
        "quality": "VALID", "offered_rps": float(rate), "slo_passed": passed,
    }


def _forecast(context):
    return forecast_budget(context, 25, start_rps=50, precision=0.10)


@pytest.mark.parametrize("capacity", [0, 1, 7, 37, 50, 64, 99, 150, 333, 640, 999, 1000, 5000])
def test_forecast_brackets_the_experiments_the_planner_actually_runs(capacity):
    """Run the planner against a service that passes up to `capacity` rps; every forecast must hold."""
    planner, history = RuleBasedPlanningBackend(), []
    forecasts = []
    while True:
        context = _context(history)
        forecasts.append(_forecast(context))
        decision = asyncio.run(planner.generate(context))
        if decision.type == "STOP":
            assert decision.reason in {"OBJECTIVE_REACHED", "NO_FEASIBLE_EXPERIMENT"}
            break
        rate = decision.proposal.load.rate_rps
        history.append(_measured(rate, rate <= capacity, n=len(history) + 1))
    for done, forecast in enumerate(forecasts):
        assert forecast.min_experiments <= len(history) - done <= forecast.max_experiments


def test_characterization_needs_one_measurement():
    assert _forecast(_context(objective="performance_characterization")).max_experiments == 1
    measured = _context([_measured(200, True)], objective="performance_characterization")
    assert _forecast(measured).max_experiments == 0


def test_analysis_reports_spent_and_remaining_money():
    forecast = _forecast(_context(remaining={**PLENTY, "cost_usd": 3}))
    assert forecast.spent_usd == pytest.approx(2)
    assert forecast.cost_per_experiment_usd == pytest.approx(0.025)
    assert forecast.min_cost_usd == pytest.approx(forecast.min_experiments * 0.025)
    assert "spent $2.00, $3.00 left" in forecast.summary()


def test_proposal_explains_the_forecast():
    decision = asyncio.run(RuleBasedPlanningBackend().generate(_context()))
    assert decision.type == "PROPOSE"
    assert "Budget forecast:" in decision.justification.rationale


@pytest.mark.parametrize("remaining, missing", [
    ({**PLENTY, "experiments": 1}, "experiments (only 1 left)"),
    ({**PLENTY, "runtime_seconds": 30}, "of runtime (only 30s left)"),
    ({**PLENTY, "cost_usd": 0.03}, "more)"),
])
def test_planner_stops_when_even_the_best_case_does_not_fit(remaining, missing):
    """From scratch, a capacity search needs at least two experiments to bound the capacity from both sides."""
    decision = asyncio.run(RuleBasedPlanningBackend().generate(_context(remaining=remaining)))
    assert decision.type == "STOP" and decision.reason == "BUDGET_EXHAUSTED"
    assert missing in decision.justification.rationale


def test_bisection_ends_within_the_precision():
    assert _forecast(_context([_measured(400, True), _measured(440, False, n=2)])).max_experiments == 0
    assert _forecast(_context([_measured(400, True), _measured(480, False, n=2)])).min_experiments == 1


def test_campaign_in_progress_keeps_narrowing_when_the_budget_cannot_finish():
    """Once evidence exists, a short budget still buys a tighter range, so the planner proposes instead of stopping."""
    two_left = _context([_measured(400, True), _measured(800, False, n=2)], remaining={**PLENTY, "experiments": 2})
    assert not _forecast(two_left).fits
    decision = asyncio.run(RuleBasedPlanningBackend().generate(two_left))
    assert decision.type == "PROPOSE" and decision.proposal.load.rate_rps == 600
    assert "Budget forecast:" in decision.justification.rationale


def test_gate_still_applies_while_nothing_has_been_measured():
    rejected = {**_measured(50, None), "status": "REJECTED", "quality": None, "offered_rps": None}
    decision = asyncio.run(RuleBasedPlanningBackend().generate(
        _context([rejected], remaining={**PLENTY, "experiments": 2})))
    assert decision.type == "STOP" and decision.reason == "BUDGET_EXHAUSTED"


@pytest.mark.parametrize("offered, history", [(0.2, []), (0.0, [_measured(50, False, n=2)])])
def test_fractional_or_zero_rates_end_the_projection(offered, history):
    forecast = _forecast(_context([{**_measured(1, True), "offered_rps": offered}, *history]))
    assert forecast.min_experiments <= forecast.max_experiments


def test_shortened_characterization_run_that_fits_is_not_rejected():
    """Review on #15: 20s left fits one 5s warm-up + 15s run; the single remaining run is priced at its real length."""
    context = _context(remaining={**PLENTY, "runtime_seconds": 20}, objective="performance_characterization")
    decision = asyncio.run(RuleBasedPlanningBackend().generate(context))
    assert decision.type == "PROPOSE" and decision.proposal.load.total_duration_seconds == 20
    assert "1 more experiment of 20s" in decision.justification.rationale


def test_partial_evidence_does_not_count_as_a_bound():
    partial = {**_measured(50, True), "quality": "PARTIAL"}
    assert _forecast(_context([partial])).min_experiments == _forecast(_context()).min_experiments
    decision = asyncio.run(RuleBasedPlanningBackend().generate(
        _context([partial], remaining={**PLENTY, "experiments": 2})))
    assert decision.type == "STOP" and decision.reason == "BUDGET_EXHAUSTED"


def test_forecast_prices_the_usual_experiment_length_not_a_shortened_one():
    short_runtime = _context([_measured(400, True), _measured(800, False, n=2)],
                             remaining={**PLENTY, "runtime_seconds": 22})
    decision = asyncio.run(RuleBasedPlanningBackend().generate(short_runtime))
    assert decision.proposal.load.total_duration_seconds == 22
    assert "experiments of 25s" in decision.justification.rationale
