"""Views of a campaign that the coordinator sends to harness (policy). Change what they receive here.

The Planning Agent receives Lareina's PlanningContext instead (engine._planning_context).
"""

from typing import Any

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
