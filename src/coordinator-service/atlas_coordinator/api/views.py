"""What the public API sends back. Change the replies to the frontend here."""

from typing import Any

from atlas_coordinator.workflow.estimate import compute_estimate, reported_stop_reason, reported_stop_decisions
from atlas_coordinator.workflow.models import CampaignRecord
from atlas_coordinator.workflow.phases import WAITING_PHASES, Status
from atlas_contracts.flow import mask_secrets


def health(record: CampaignRecord) -> str:
    """green | amber | red, shown by the ATLAS mascot (docs/design/user-interaction.md §3)."""
    if record.status in (Status.FAILED, Status.CANCELLED):
        return "red"
    if record.status == Status.FINISHED:
        return "green" if reported_stop_reason(record) == "OBJECTIVE_REACHED" else "amber"
    rnd = record.round
    last = max(record.experiments.values(), key=lambda e: e.iteration, default=None)
    if rnd and rnd.provisioning == "FAILED":
        return "red"
    if last and (last.runs and (last.runs[-1].get("status") or "").upper() in ("FAILED", "TIMED_OUT")):
        return "red"
    if record.phase in WAITING_PHASES or (rnd and rnd.planning == "DEFERRED") or record.consecutive_replans:
        return "amber"
    if last and last.evidence and (last.evidence.get("quality") or {}).get("status") in ("PARTIAL", "INVALID"):
        return "amber"
    return "green"


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def campaign_summary(record: CampaignRecord) -> dict[str, Any]:
    capacity = compute_estimate(record)["capacity"]
    headline = None
    if capacity["lower_rps"] and capacity["upper_rps"]:
        headline = f"≈ {capacity['point_rps']:g} rps (between {capacity['lower_rps']:g} and {capacity['upper_rps']:g})"
    elif capacity["lower_rps"]:
        headline = f"at least {capacity['lower_rps']:g} rps"
    flows = [e.evidence["flow"] for e in sorted(record.experiments.values(), key=lambda e: e.iteration)
             if (e.evidence or {}).get("flow")]
    if flows:
        headline = f"flow {flows[-1]['verdict']}: {flows[-1]['completed']}/{flows[-1]['journeys']} journeys"
    method, path = record.spec_value("workload.method"), record.spec_value("workload.path")
    return {
        "id": record.id,
        "title": record.title,
        "status": record.status.value,
        "phase": record.phase.value,
        "stop_reason": reported_stop_reason(record),
        "objective": record.spec_value("objective.type"),
        "target": record.spec_value("target.image") or record.spec_value("target.git.url")
        or record.spec_value("target.url") or ("Uploaded image" if record.upload else None),
        "endpoint": f"{method} {path}" if method and path else None,  # runs are comparable only for the same request
        "session_id": record.session_id,
        "campaign_index": record.campaign_index,
        "related_campaign_ids": record.related_campaign_ids,
        "experiments": len(record.experiments),
        "headline": headline,
        "health": health(record),
        "created_at": _iso(record.created_at),
        "finished_at": _iso(record.finished_at),
    }


def campaign_detail(record: CampaignRecord, last_event_seq: int = 0) -> dict[str, Any]:
    """Secret flow inputs are masked everywhere in it (spec, specs, validation): they never leave the coordinator."""
    latest = record.latest_spec
    return mask_secrets({
        **campaign_summary(record),
        "upload_id": record.upload_id,
        "iteration": record.iteration,
        "spec_version": latest.version if latest else None,
        "approved_spec_version": record.approved_spec_version,
        "validation": latest.validation if latest else None,
        "specs": latest.specs if latest else [],  # every campaign of the request (approval screen)
        "total_budget_usd": latest.total_budget_usd if latest else None,
        "field_sources": latest.field_sources if latest else {},
        "spec": record.spec,
        "pending_questions": record.pending_questions,
        "current_service": record.current_service,
        "remaining_budget": record.remaining_budget,
        "round": record.round.model_dump(mode="json") if record.round else None,
        "estimate": compute_estimate(record),
        "last_stop_decision": reported_stop_decisions(record)[-1] if record.stop_decisions else None,
        "stop_requested": record.stop_requested_at is not None,
        "last_error": record.last_error,
        "last_event_seq": last_event_seq,
    })


def experiment_view(record: CampaignRecord, experiment_id: str) -> dict[str, Any]:
    experiment = record.experiments[experiment_id]
    return experiment.model_dump(mode="json")
