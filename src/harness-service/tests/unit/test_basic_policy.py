"""Basic Policy Validator placeholder (atlas_harness.policy_validator.basic)."""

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
        "campaign_spec": SPEC,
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
