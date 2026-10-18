"""Owner: Lareina (Jiayu). Planning results, experiments and runs. Starter endpoints; extend freely."""

from fastapi import APIRouter, Depends

from atlas_coordinator.api.deps import get_documents, get_settings, load_campaign
from atlas_coordinator.api.errors import ApiError
from atlas_coordinator.config import Settings
from atlas_coordinator.store.base import DocumentStore
from atlas_coordinator.workflow.models import CampaignRecord

router = APIRouter(prefix="/api/v1/campaigns/{campaign_id}", tags=["experiments"])


@router.get("/planning")
async def planning(record: CampaignRecord = Depends(load_campaign)) -> list[dict]:
    return record.planning_results


@router.get("/history")
async def history(
    record: CampaignRecord = Depends(load_campaign),
    documents: DocumentStore = Depends(get_documents),
    settings: Settings = Depends(get_settings),
) -> list[dict]:
    """Exactly the history the Planning Agent receives next round (PlanningContext.history), from the evidence store."""
    summaries = await documents.history(record.id, limit=settings.history_limit)
    return [summary.model_dump(mode="json") for summary in summaries]


@router.get("/experiments")
async def experiments(record: CampaignRecord = Depends(load_campaign)) -> list[dict]:
    ordered = sorted(record.experiments.values(), key=lambda e: e.iteration)
    return [experiment.model_dump(mode="json") for experiment in ordered]


@router.get("/runs/{run_id}")
async def run(run_id: str, record: CampaignRecord = Depends(load_campaign)) -> dict:
    for experiment in record.experiments.values():
        for item in experiment.runs:
            if item.get("run_id") == run_id:
                return {"experiment_id": experiment.id, **item, "evidence": experiment.evidence}
    raise ApiError(404, "NOT_FOUND", f"run {run_id} not found")
