"""Basic Policy Validator (placeholder until Yuanke's validator lands).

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
from atlas_contracts.request import COST_PER_SECOND_USD

POLICY_VERSION = "local-basic-1"


class BasicPolicyValidator:
    def __init__(self, state_dir: Path, active_runs: Callable[[], int], max_concurrent_runs: int = 1) -> None:
        self.dir = state_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self.active_runs = active_runs
        self.max_concurrent_runs = max_concurrent_runs

    def _path(self, *key: Any) -> Path:
        return self.dir / (hashlib.sha256(json.dumps(key).encode()).hexdigest() + ".json")

    def decide(self, body: dict[str, Any]) -> dict[str, Any]:
        experiment_id, attempt = body["experiment_id"], int(body.get("attempt", 1))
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
        except (KeyError, ValidationError) as exc:
            return _rejected("the proposal does not match the ExperimentSpec contract", ["contract"], str(exc)[:300])
        load, limits = experiment.load, campaign.constraints.execution
        budget = (body.get("campaign_state") or {}).get("remaining_budget") or {}
        seconds = load.total_duration_seconds
        violations = []
        if load.rate_rps > limits.max_rps:
            violations.append(f"execution.max_rps: {load.rate_rps} > {limits.max_rps}")
        if seconds > limits.max_experiment_duration_sec:
            violations.append(
                f"execution.max_experiment_duration_sec: {seconds} > {limits.max_experiment_duration_sec}"
            )
        if load.max_vus > max(limits.max_concurrency, 10) * 10:
            violations.append(f"load.max_vus {load.max_vus} is far above max_concurrency {limits.max_concurrency}")
        if budget.get("experiments") is not None and budget["experiments"] < 1:
            violations.append("budget.experiments: none left")
        if budget.get("runtime_seconds") is not None and seconds > budget["runtime_seconds"]:
            violations.append(f"budget.runtime_seconds: {seconds} > {budget['runtime_seconds']}")
        if budget.get("cost_usd") is not None and seconds * COST_PER_SECOND_USD > budget["cost_usd"] + 1e-9:
            violations.append(f"budget.cost_usd: {seconds * COST_PER_SECOND_USD:.3f} > {budget['cost_usd']}")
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
