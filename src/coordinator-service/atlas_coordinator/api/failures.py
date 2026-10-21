"""Expose the recorded cause of an unsuccessful campaign, without guessing a diagnosis."""
from atlas_coordinator.workflow.models import CampaignRecord


def campaign_failure(record: CampaignRecord) -> dict | None:
    if record.status.value == "CANCELLED" or record.stop_reason is None:
        return None
    reason = record.stop_reason.value
    if reason in {"OBJECTIVE_REACHED", "BUDGET_EXHAUSTED"} and record.status.value != "FAILED":
        return None  # Do not present an earlier, recovered attempt as the final outcome.
    if reason == "REQUEST_REJECTED":
        validation = (record.latest_spec.validation or {}) if record.latest_spec else {}
        messages = [i.get("message", "") for i in validation.get("issues", [])]
        if not any(messages):
            messages = [m.content for m in record.messages if m.role == "system"][-1:]
        return {"stage": "Request", "reason": "\n".join(messages) or "The request was not accepted."}
    rounds = record.rounds + ([record.round] if record.round else [])
    if rounds:
        rnd = rounds[-1]
        if rnd.provisioning == "FAILED":
            cause = rnd.provisioning_error or (rnd.deployment or {}).get("reason") or (rnd.provisioning_proposal or {}).get("reason")
            return {"stage": "Service setup", "reason": cause or "The service could not be started. No detailed reason was recorded."}
        if rnd.planning in {"FAILED", "STOPPED"} and record.planning_results:
            plan = record.planning_results[-1]
            cause = plan.get("message") or (plan.get("justification") or {}).get("rationale") or plan.get("reason")
            if cause:
                return {"stage": "Test planning", "reason": cause}
    if record.last_error and record.status.value == "FAILED":
        return {"stage": "Test workflow", "reason": record.last_error}
    experiments = sorted(record.experiments.values(), key=lambda e: e.iteration)
    if experiments:
        experiment = experiments[-1]
        policy = experiment.policy_decisions[-1] if experiment.policy_decisions else {}
        if policy.get("status") == "REJECTED":
            return {"stage": "Test limits", "reason": policy.get("reason") or "; ".join(policy.get("violations") or []) or "The test exceeded an allowed limit."}
        if experiment.runs and experiment.runs[-1].get("status") in {"FAILED", "TIMED_OUT"}:
            run = experiment.runs[-1]
            return {"stage": "Load test", "reason": run.get("reason") or f"Load test {run.get('status')}", "experiment_id": experiment.id}
    decision = record.stop_decisions[-1] if record.stop_decisions else {}
    if decision.get("explanation"):
        return {"stage": "Test conclusion", "reason": decision["explanation"]}
    if record.status.value == "FAILED":
        return {"stage": "Test workflow", "reason": "The test failed, but no detailed reason was recorded."}
    return None
