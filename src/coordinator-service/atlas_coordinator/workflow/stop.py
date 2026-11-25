"""Stop or continue (workflow.md §6). Deterministic; rules are checked in order."""

from typing import Any

from atlas_coordinator.config import Settings
from atlas_coordinator.workflow.estimate import compute_estimate, characterization_covered
from atlas_coordinator.workflow.models import CampaignRecord
from atlas_coordinator.workflow.phases import StopReason

PLANNER_STOP_REASONS = {
    "OBJECTIVE_REACHED": StopReason.OBJECTIVE_REACHED,
    "BUDGET_EXHAUSTED": StopReason.BUDGET_EXHAUSTED,
    "NO_FEASIBLE_EXPERIMENT": StopReason.NO_FEASIBLE_EXPERIMENT,
    "INSUFFICIENT_INFORMATION": StopReason.INSUFFICIENT_INFORMATION,
}


def evaluate_stop(record: CampaignRecord, settings: Settings) -> dict[str, Any]:
    estimate = compute_estimate(record)
    capacity = estimate["capacity"]
    objective = record.spec_value("objective.type") or ""  # CampaignSpec objective (shared contracts)
    rnd = record.round

    def decide(reason: StopReason | None, explanation: str) -> dict[str, Any]:
        return {
            "iteration": record.iteration,
            "decision": "STOP" if reason else "CONTINUE",
            "reason": reason.value if reason else None,
            "estimate": estimate,
            "explanation": explanation,
        }

    # 1. cancellation
    if record.stop_requested_at:
        return decide(StopReason.CANCELLED, record.stop_request_reason or "stop requested")
    # 2. repeated failure
    if record.consecutive_replans > settings.max_replans:
        return decide(StopReason.FAILURE, f"{record.consecutive_replans} rejected or failed plans in a row")
    if record.consecutive_failed_experiments >= settings.max_failed_experiments_in_a_row:
        return decide(StopReason.FAILURE, f"{record.consecutive_failed_experiments} failed experiments in a row")
    # 3. a user flow is one run: stop once it produced evidence (the verdict is the result, PASS or FAIL)
    if objective == "flow_verification":
        flows = [e.evidence["flow"] for e in record.experiments.values()
                 if e.status == "FINISHED" and (e.evidence or {}).get("flow")]
        if flows:
            return decide(StopReason.OBJECTIVE_REACHED, f"user flow {flows[-1]['verdict']}: {flows[-1]['summary']}")
    # 3b. capacity precision
    precision = settings.capacity_precision  # the shared CampaignSpec has no precision field yet
    min_valid = settings.min_valid_experiments
    width = capacity["relative_width"]
    precision_met = width is not None and width <= precision and capacity["valid_experiments"] >= min_valid
    if objective == "capacity_estimation" and precision_met:
        return decide(
            StopReason.OBJECTIVE_REACHED,
            f"capacity between {capacity['lower_rps']:g} and {capacity['upper_rps']:g} rps "
            f"(width {width:.0%} <= {precision:.0%})",
        )
    # 4. characterization coverage
    if objective == "performance_characterization":
        wanted = record.spec_value("workload.target_rps")
        if characterization_covered(record):
            return decide(StopReason.OBJECTIVE_REACHED, f"valid evidence at the requested {wanted} rps")
        attempted = [e.evidence for e in record.experiments.values()
                     if e.evidence and e.evidence.get("offered_rps") == wanted]
        if attempted:
            achieved = attempted[-1].get("achieved_rps")
            return decide(StopReason.INSUFFICIENT_INFORMATION,
                          f"requested {wanted} rps was not validated; measured {achieved} rps; "
                          "measurement quality is insufficient to establish performance at the target load")
    # 5. planner STOP (advisory: for capacity, OBJECTIVE_REACHED needs the precision rule)
    if rnd and rnd.planning == "STOPPED":
        reason = PLANNER_STOP_REASONS.get((rnd.planner_stop_reason or "").upper(), StopReason.INSUFFICIENT_INFORMATION)
        if reason is StopReason.OBJECTIVE_REACHED and (
            (objective == "capacity_estimation" and not precision_met)
            or (objective == "performance_characterization" and not characterization_covered(record))
        ):
            reason = StopReason.INSUFFICIENT_INFORMATION
        return decide(reason, f"planner stopped: {rnd.planner_stop_reason}")
    # 6. budget
    if record.remaining_budget.get("experiments", 1) <= 0:
        return decide(StopReason.BUDGET_EXHAUSTED, "no experiments left in the budget")
    if record.remaining_budget.get("runtime_seconds", 1) <= 0:
        return decide(StopReason.BUDGET_EXHAUSTED, "no runtime left in the budget")
    if record.remaining_budget.get("cost_usd", 1) <= 0:
        return decide(StopReason.BUDGET_EXHAUSTED, "no money left in the budget")
    # 7. continue
    return decide(None, "continue to the next round")
