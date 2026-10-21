"""Owner: Akul. Per-round deployments of the service under test. Starter endpoints; extend freely."""

from fastapi import APIRouter, Depends

from atlas_coordinator.api.deps import load_campaign
from atlas_coordinator.workflow.models import CampaignRecord

router = APIRouter(prefix="/api/v1/campaigns/{campaign_id}", tags=["deployments"])


@router.get("/deployments")
async def deployments(record: CampaignRecord = Depends(load_campaign)) -> list[dict]:
    rounds = record.rounds + ([record.round] if record.round else [])
    return [
        {
            "iteration": rnd.iteration,
            "attempt": rnd.attempt,
            "deployment_id": rnd.deployment_id,
            "status": rnd.provisioning,
            "reason": rnd.provisioning_error,
            "service": rnd.service,
            "service_endpoint": rnd.service_endpoint,
            "host_endpoint": rnd.host_endpoint,
            "worker": rnd.deployment,
            "cleaned": rnd.deployment_cleaned,
            "proposal": rnd.provisioning_proposal,  # compose_yaml + service_name
        }
        for rnd in rounds
    ]
