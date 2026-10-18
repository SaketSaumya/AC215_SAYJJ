"""PlanningContext.history: the campaign's earlier experiments, read by the coordinator from the evidence store."""

import pytest
from pydantic import ValidationError

from atlas_contracts.planning import ExperimentSummary, PlanningContext

SPEC = {
    "target": {"type": "docker_image", "image": "ghcr.io/grafana/quickpizza-local:latest", "port": 3333},
    "objective": {"type": "capacity_estimation"},
    "slo": {"p95_latency_ms": 300, "max_error_rate": 0.01},
    "workload": {"method": "GET", "path": "/"},
    "constraints": {
        "budget": {"max_experiments": 8, "max_total_runtime_sec": 1800, "max_cost_usd": 2.5},
        "execution": {"max_rps": 1000, "max_concurrency": 200, "max_experiment_duration_sec": 120},
    },
}
LOAD = {"rate_rps": 300, "duration_seconds": 60, "warmup_seconds": 10, "pre_allocated_vus": 50, "max_vus": 200}
BUDGET = {"experiments": 5, "runtime_seconds": 900, "cost_usd": 1.2}


def summary(**extra):
    return {"experiment_id": "e1", "iteration": 1, "status": "FINISHED", "proposal": {"load": LOAD, "hypothesis": "h"}, **extra}


def test_history_defaults_to_empty_for_the_first_round():
    context = PlanningContext(campaign_id="c1", campaign_spec=SPEC, iteration=1, remaining_budget=BUDGET)
    assert context.history == []


def test_history_carries_measurements_rejections_and_feedback():
    measured = summary(
        quality="VALID",
        offered_rps=300.0,
        p95_latency_ms=80.0,
        slo_results=[{"slo": "p95_latency_ms", "limit": 300, "observed": 80, "status": "PASS"}],
        slo_passed=True,
        findings=["within SLO"],
    )
    rejected = summary(experiment_id="e2", iteration=2, status="REJECTED", rejection="execution.max_rps")
    context = PlanningContext(
        campaign_id="c1", campaign_spec=SPEC, iteration=3, remaining_budget=BUDGET, history=[measured, rejected]
    )
    assert context.history[0].slo_passed is True and context.history[1].rejection == "execution.max_rps"


def test_history_entries_keep_the_strict_experiment_contract():
    with pytest.raises(ValidationError):
        ExperimentSummary.model_validate(summary(proposal={"load": {**LOAD, "rate_rps": 99.5}, "hypothesis": "h"}))
    with pytest.raises(ValidationError):
        ExperimentSummary.model_validate(summary(status="DONE"))
