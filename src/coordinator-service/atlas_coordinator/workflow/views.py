"""Views of a campaign that the coordinator sends to agents and harness. Change what they receive here."""

from typing import Any

from atlas_coordinator.workflow.estimate import evidence_rows
from atlas_coordinator.workflow.models import CampaignRecord


def state_view(record: CampaignRecord) -> dict[str, Any]:
    return {
        "status": record.status.value,
        "phase": record.phase.value,
        "iteration": record.iteration,
        "remaining_budget": record.remaining_budget,
        "current_service": record.current_service,
        "consecutive_replans": record.consecutive_replans,
    }


def planning_view(record: CampaignRecord, precision: float = 0.10, min_valid: int = 3) -> dict[str, Any]:
    """PlanningContext.campaign: spec, state and a summarized history with feedback (agents.md, engineered context)."""
    history = []
    for row in evidence_rows(record):
        experiment = record.experiments[row["experiment_id"]]
        history.append({**row, "spec": experiment.spec, "feedback": experiment.feedback})
    return {
        "campaign_id": record.id,
        "spec": record.spec,
        "state": state_view(record),
        "history": history,
        "stop_rules": {"capacity_precision": precision, "min_valid_experiments": min_valid},
    }
