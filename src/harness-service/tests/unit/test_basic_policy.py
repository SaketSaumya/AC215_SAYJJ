"""Local policy decisions: campaign limits, trustworthy budget input, and retries."""

from copy import deepcopy

import pytest

from atlas_harness.policy_validator.basic import BasicPolicyValidator

SPEC = {
    "target": {"type": "docker_image", "image": "ghcr.io/grafana/quickpizza-local:latest", "port": 3333},
    "objective": {"type": "capacity_estimation"},
    "slo": {"p95_latency_ms": 300},
    "workload": {"method": "GET", "path": "/"},
    "constraints": {
        "budget": {"max_experiments": 10, "max_total_runtime_sec": 3600, "max_cost_usd": 5},
        "execution": {"max_rps": 1000, "max_concurrency": 100, "max_experiment_duration_sec": 300},
    },
}
LOAD = {"rate_rps": 100, "duration_seconds": 20, "warmup_seconds": 5, "pre_allocated_vus": 25, "max_vus": 100}


def _body(experiment_id="e1", attempt=1, **load):
    return {
        "experiment_id": experiment_id,
        "attempt": attempt,
        "experiment_spec": {"load": {**LOAD, **load}, "hypothesis": "h"},
        "campaign_spec": deepcopy(SPEC),
        "campaign_state": {"remaining_budget": {"experiments": 5, "runtime_seconds": 600, "cost_usd": 2}},
    }


def test_approval_is_idempotent_and_recorded_for_the_executor(tmp_path):
    policy = BasicPolicyValidator(tmp_path, active_runs=lambda: 0)
    first = policy.decide(_body())
    assert first["status"] == "APPROVED" and policy.decide(_body()) == first
    run_id = first["authorized_plan"]["run_id"]
    assert policy.authorized_plan(run_id)["experiment_spec"]["load"]["rate_rps"] == 100
    assert BasicPolicyValidator(tmp_path, active_runs=lambda: 0).authorized_plan(run_id) is not None  # survives restart


def test_limits_and_budget_are_enforced(tmp_path):
    policy = BasicPolicyValidator(tmp_path, active_runs=lambda: 0)
    over = policy.decide(_body("e2", rate_rps=5000))
    assert over["status"] == "REJECTED" and "execution.max_rps" in over["violations"]
    body = _body("e3")
    body["campaign_state"]["remaining_budget"]["runtime_seconds"] = 10
    assert "budget.runtime_seconds" in policy.decide(body)["violations"]


def test_busy_generator_defers(tmp_path):
    busy = BasicPolicyValidator(tmp_path, active_runs=lambda: 1, max_concurrent_runs=1)
    decision = busy.decide(_body("e4"))
    assert decision["status"] == "DEFERRED" and decision["retry_after_seconds"] > 0


def test_exact_limits_are_allowed_and_warmup_consumes_budget(tmp_path):
    body = _body(rate_rps=1000)
    body["campaign_spec"]["constraints"]["execution"]["max_experiment_duration_sec"] = 25
    body["campaign_state"]["remaining_budget"] = {"experiments": 1, "runtime_seconds": 25, "cost_usd": 0.025}
    policy = BasicPolicyValidator(tmp_path, active_runs=lambda: 0)
    assert policy.decide(body)["status"] == "APPROVED"  # 5 s warm-up + 20 s measurement


@pytest.mark.parametrize("field,value", [("experiments", 0), ("runtime_seconds", 24), ("cost_usd", 0.024)])
def test_insufficient_budget_is_rejected_before_checking_busy_generator(tmp_path, field, value):
    body = _body()
    body["campaign_state"]["remaining_budget"][field] = value
    policy = BasicPolicyValidator(tmp_path, active_runs=lambda: 1)
    decision = policy.decide(body)
    assert decision["status"] == "REJECTED" and f"budget.{field}" in decision["violations"]


def test_per_experiment_duration_includes_warmup(tmp_path):
    body = _body()
    body["campaign_spec"]["constraints"]["execution"]["max_experiment_duration_sec"] = 24
    decision = BasicPolicyValidator(tmp_path, active_runs=lambda: 0).decide(body)
    assert "execution.max_experiment_duration_sec" in decision["violations"]


@pytest.mark.parametrize("rate,expected", [(100, "APPROVED"), (99, "REJECTED"), (101, "REJECTED")])
def test_characterization_preserves_user_requested_rate(tmp_path, rate, expected):
    body = _body(rate_rps=rate)
    body["campaign_spec"]["objective"]["type"] = "performance_characterization"
    body["campaign_spec"]["workload"]["target_rps"] = 100
    decision = BasicPolicyValidator(tmp_path, active_runs=lambda: 0).decide(body)
    assert decision["status"] == expected
    if expected == "REJECTED":
        assert "workload.target_rps" in decision["violations"]


@pytest.mark.parametrize(
    "missing", ["campaign_state", "remaining_budget", "experiments", "runtime_seconds", "cost_usd"]
)
def test_missing_budget_does_not_bypass_checks(tmp_path, missing):
    body = _body()
    if missing == "campaign_state":
        del body[missing]
    elif missing == "remaining_budget":
        del body["campaign_state"][missing]
    else:
        del body["campaign_state"]["remaining_budget"][missing]
    decision = BasicPolicyValidator(tmp_path, active_runs=lambda: 0).decide(body)
    assert decision["status"] == "REJECTED" and "contract" in decision["violations"]
    assert "authorized_plan" not in decision


@pytest.mark.parametrize(
    "field,value",
    [
        ("experiments", True),
        ("experiments", 1.5),
        ("runtime_seconds", -1),
        ("cost_usd", float("nan")),
        ("cost_usd", float("inf")),
        ("cost_usd", True),
    ],
)
def test_malformed_budget_is_rejected(tmp_path, field, value):
    body = _body()
    body["campaign_state"]["remaining_budget"][field] = value
    decision = BasicPolicyValidator(tmp_path, active_runs=lambda: 0).decide(body)
    assert decision["status"] == "REJECTED" and "contract" in decision["violations"]


@pytest.mark.parametrize("field,value", [("experiments", 11), ("runtime_seconds", 3601), ("cost_usd", 6)])
def test_remaining_budget_cannot_exceed_user_approved_budget(tmp_path, field, value):
    body = _body()
    body["campaign_state"]["remaining_budget"][field] = value
    decision = BasicPolicyValidator(tmp_path, active_runs=lambda: 0).decide(body)
    assert decision["status"] == "REJECTED" and f"budget.{field}" in decision["violations"]


@pytest.mark.parametrize(
    "field,value", [("experiment_id", ""), ("experiment_id", None), ("attempt", True), ("attempt", 1.5), ("attempt", 0)]
)
def test_invalid_decision_identity_returns_rejection(tmp_path, field, value):
    body = _body()
    body[field] = value
    decision = BasicPolicyValidator(tmp_path, active_runs=lambda: 0).decide(body)
    assert decision["status"] == "REJECTED" and "contract" in decision["violations"]
    assert not list(tmp_path.glob("*.json"))


def test_deferred_proposal_is_rechecked_when_slot_becomes_free(tmp_path):
    active = [1]
    policy = BasicPolicyValidator(tmp_path, active_runs=lambda: active[0])
    body = _body()
    assert policy.decide(body)["status"] == "DEFERRED"
    active[0] = 0
    approved = policy.decide(body)
    assert approved["status"] == "APPROVED"
    assert policy.decide(body) == approved
