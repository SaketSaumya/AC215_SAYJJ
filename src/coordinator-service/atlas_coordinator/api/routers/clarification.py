"""Owner: Jiaqing (Remi). Clarification messages and answers, request draft, spec versions.

Starter endpoints wired to the workflow; change the replies freely (docs/design/api.md).
"""

from fastapi import APIRouter, Depends

from atlas_coordinator.api.deps import get_store, load_campaign, update_campaign
from atlas_coordinator.api.errors import ApiError
from atlas_coordinator.api.schemas import Answer, CampaignDetail
from atlas_coordinator.api.views import campaign_detail
from atlas_coordinator.store.base import Store
from atlas_coordinator.workflow import commands
from atlas_coordinator.workflow.models import CampaignRecord

router = APIRouter(prefix="/api/v1/campaigns/{campaign_id}", tags=["clarification"])


@router.get("/messages")
async def messages(record: CampaignRecord = Depends(load_campaign)) -> list[dict]:
    return [msg.model_dump(mode="json") for msg in record.messages]


@router.post("/messages", status_code=202, response_model=CampaignDetail)
async def answer(body: Answer, record: CampaignRecord = Depends(load_campaign), store: Store = Depends(get_store)):
    saved = await update_campaign(store, record.id, lambda r: commands.answer(r, body.content, body.spec))
    return campaign_detail(saved)


@router.get("/draft")
async def draft(record: CampaignRecord = Depends(load_campaign)) -> dict:
    return {"round": record.understanding_round, "draft": record.draft, "questions": record.pending_questions}


@router.get("/specs")
async def specs(record: CampaignRecord = Depends(load_campaign)) -> list[dict]:
    return [version.model_dump(mode="json") for version in record.spec_versions]


@router.get("/specs/{version}")
async def spec(version: int, record: CampaignRecord = Depends(load_campaign)) -> dict:
    for item in record.spec_versions:
        if item.version == version:
            return item.model_dump(mode="json")
    raise ApiError(404, "NOT_FOUND", f"spec version {version} not found")
