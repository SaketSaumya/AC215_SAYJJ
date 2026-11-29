"""Local Policy Validator: deterministic campaign-limit and remaining-budget checks.

Deterministic checks of one proposed experiment against the approved campaign and its remaining budget, plus a
platform-wide run slot. APPROVED creates the AuthorizedPlan (with the run_id the Executor will use); REJECTED gives
reasons the planner sees in its history; DEFERRED asks the coordinator to retry later. Decisions are idempotent on
(experiment_id, attempt) and persisted as JSON files, so the Executor's pre-run verification survives a restart.
"""

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from atlas_contracts.campaign import CampaignSpec
from atlas_contracts.experiment import ExperimentSpec
from atlas_contracts.planning import RemainingBudget
from atlas_contracts.request import COST_PER_SECOND_USD

POLICY_VERSION = "local-basic-2"


def check_experiment_rules(experiment: ExperimentSpec, campaign: CampaignSpec, budget: RemainingBudget) -> list[str]:
    """Return all rule violations without allocating resources or changing state.

    The Coordinator supplies remaining budget. Warm-up consumes runtime and cost
    even though the Result Processor excludes it from measurement statistics.
    This function does not establish platform-wide admission or reservations.
    """
    load, limits = experiment.load, campaign.constraints.execution
    approved_budget = campaign.constraints.budget
    seconds = load.total_duration_seconds
    violations = []
    if load.executor == "per-vu-iterations":
        # A user flow: a fixed number of users repeating the journey; rate_rps only states the user count.
        flow = campaign.flow
        if campaign.objective.type.value != "flow_verification" or flow is None:
            violations.append("load.executor: per-vu-iterations runs only a flow_verification campaign")
        elif (load.max_vus, load.iterations) != (flow.run.users, flow.run.journeys_per_user):
            violations.append("load: preserve the user's flow run size (users and journeys per user)")
        if load.max_vus > limits.max_concurrency:
            violations.append(f"execution.max_concurrency: {load.max_vus} users > {limits.max_concurrency}")
    elif load.rate_rps > limits.max_rps:
        violations.append(f"execution.max_rps: {load.rate_rps} > {limits.max_rps}")
    if seconds > limits.max_experiment_duration_sec:
        violations.append(f"execution.max_experiment_duration_sec: {seconds} > {limits.max_experiment_duration_sec}")
    if (
        campaign.objective.type.value == "performance_characterization"
        and load.rate_rps != campaign.workload.target_rps
    ):
        violations.append("workload.target_rps: preserve the user's characterization rate")

    # Preserve the integration's existing coarse local VU guard. VUs are not a
    # general HTTP concurrency guarantee; a formal mapping/cap remains to agree.
    if load.max_vus > max(limits.max_concurrency, 10) * 10:
        violations.append(f"load.max_vus: {load.max_vus} is far above max_concurrency {limits.max_concurrency}")

    if budget.experiments < 1:
        violations.append("budget.experiments: none left")
    if seconds > budget.runtime_seconds:
        violations.append(f"budget.runtime_seconds: {seconds} > {budget.runtime_seconds}")
    estimated_cost = seconds * COST_PER_SECOND_USD
    if estimated_cost > budget.cost_usd + 1e-9:
        violations.append(f"budget.cost_usd: {estimated_cost:.3f} > {budget.cost_usd}")

    # A stale/incorrect state snapshot must not grant more than the user approved.
    for field, remaining, approved in (
        ("experiments", budget.experiments, approved_budget.max_experiments),
        ("runtime_seconds", budget.runtime_seconds, approved_budget.max_total_runtime_sec),
        ("cost_usd", budget.cost_usd, approved_budget.max_cost_usd),
    ):
        if remaining > approved:
            violations.append(f"budget.{field}: remaining budget exceeds the campaign's approved limit")
    return violations


class BasicPolicyValidator:
    def __init__(self, state_dir: Path, active_runs: Callable[[], int], max_concurrent_runs: int = 1) -> None:
        self.dir = state_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self.active_runs = active_runs
        self.max_concurrent_runs = max_concurrent_runs

    def _path(self, *key: Any) -> Path:
        return self.dir / (hashlib.sha256(json.dumps(key).encode()).hexdigest() + ".json")

    def decide(self, body: dict[str, Any]) -> dict[str, Any]:
        experiment_id, attempt = body.get("experiment_id"), body.get("attempt", 1)
        # Do not create an authorization under an empty identity or coerce values
        # such as True/1.5 into a legitimate attempt number.
        if not isinstance(experiment_id, str) or not experiment_id.strip():
            return _rejected("experiment_id must be a nonempty string", ["contract"])
        if type(attempt) is not int or attempt < 1:
            return _rejected("attempt must be a positive integer", ["contract"])
        stored = self._path("decision", experiment_id, attempt)
        if stored.exists():  # idempotent: a retried call gets the same decision
            return json.loads(stored.read_text())
        decision = self._evaluate(body)
        if decision["status"] != "DEFERRED":  # deferrals are re-evaluated on the next call
            stored.write_text(json.dumps(decision))
        if decision["status"] == "APPROVED":
            self._path("run", decision["authorized_plan"]["run_id"]).write_text(json.dumps(decision["authorized_plan"]))
        return decision

    def _evaluate(self, body: dict[str, Any]) -> dict[str, Any]:
        try:
            experiment = ExperimentSpec.model_validate(body["experiment_spec"])
            campaign = CampaignSpec.model_validate(body["campaign_spec"])
            # Reuse the existing shared budget model. Missing fields must not
            # silently skip checks and grant an effectively unlimited budget.
            state = body["campaign_state"]
            if not isinstance(state, dict):
                raise ValueError("campaign_state must be an object")
            raw_budget = state["remaining_budget"]
            if isinstance(raw_budget, dict) and isinstance(raw_budget.get("cost_usd"), bool):
                raise ValueError("cost_usd must be a monetary amount, not a boolean")
            budget = RemainingBudget.model_validate(raw_budget)
        except (KeyError, ValidationError, ValueError):
            return _rejected("invalid experiment, campaign, or remaining-budget input", ["contract"])
        seconds = experiment.load.total_duration_seconds
        violations = check_experiment_rules(experiment, campaign, budget)
        if violations:
            return _rejected("; ".join(violations), [v.split(":")[0] for v in violations])
        if self.active_runs() >= self.max_concurrent_runs:
            return {"status": "DEFERRED", "reason": "the load generator is busy", "retry_after_seconds": 10}
        run_id = str(uuid.uuid4())
        return {
            "status": "APPROVED",
            "authorized_plan": {
                "experiment_id": body["experiment_id"],
                "run_id": run_id,
                "experiment_spec": experiment.model_dump(mode="json"),
                "authorization": {
                    "decision_id": str(uuid.uuid4()),
                    "policy_version": POLICY_VERSION,
                    "deadline_seconds": seconds + 60,
                },
            },
        }

    def authorized_plan(self, run_id: str) -> dict[str, Any] | None:
        path = self._path("run", run_id)
        return json.loads(path.read_text()) if path.exists() else None


def _rejected(reason: str, violations: list[str], detail: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"status": "REJECTED", "reason": reason, "violations": violations}
    if detail:
        out["detail"] = detail
    return out
