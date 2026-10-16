"""Owner: Yuanke. Policy decisions per experiment. Starter endpoint; extend freely."""

from fastapi import APIRouter, Depends

from atlas_coordinator.api.deps import load_campaign
from atlas_coordinator.workflow.models import CampaignRecord

router = APIRouter(prefix="/api/v1/campaigns/{campaign_id}", tags=["policy"])


@router.get("/policy-decisions")
async def policy_decisions(record: CampaignRecord = Depends(load_campaign)) -> list[dict]:
    return [
        {"experiment_id": e.id, "iteration": e.iteration, **decision}
        for e in sorted(record.experiments.values(), key=lambda e: e.iteration)
        for decision in e.policy_decisions
    ]
