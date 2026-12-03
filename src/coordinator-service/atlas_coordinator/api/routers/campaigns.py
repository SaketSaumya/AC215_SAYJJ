"""Owner: Saumya. Create, list and read campaigns; approve, decline, stop; events; final report."""

from fastapi import APIRouter, Depends, Query

from atlas_coordinator.api.deps import User, current_user, get_settings, get_store, load_campaign, update_campaign
from atlas_coordinator.api.errors import ApiError
from atlas_coordinator.api.schemas import (
    Approve,
    CampaignDetail,
    CampaignSummary,
    CreateCampaign,
    EventPage,
    Page,
    Reason,
)
from atlas_coordinator.api.views import campaign_detail, campaign_summary
from atlas_coordinator.api.routers.targets import remember_approved_targets
from atlas_coordinator.api.routers.uploads import resolve_upload
from atlas_coordinator.config import Settings
from atlas_coordinator.store.base import Store
from atlas_coordinator.workflow import commands
from atlas_coordinator.workflow.models import CampaignRecord
from atlas_coordinator.workflow.report import build_report
from atlas_coordinator.workflow.phases import Status

router = APIRouter(prefix="/api/v1/campaigns", tags=["campaigns"])


async def _detail(store: Store, record: CampaignRecord) -> dict:
    events = await store.events_after(record.id, 0, limit=100000)
    return campaign_detail(record, events[-1]["seq"] if events else 0)


@router.post("", status_code=202, response_model=CampaignDetail)
async def create(body: CreateCampaign, store: Store = Depends(get_store),
                 user: User = Depends(current_user), settings: Settings = Depends(get_settings)):
    if not await store.get_flag("launches_enabled", True):
        raise ApiError(409, "LAUNCHES_DISABLED", "the admin kill switch is on")
    upload = resolve_upload(settings, user.id, body.upload_id)
    record, events = commands.create_campaign(user.id, body.intent, body.spec, body.title, body.target_id)
    record.upload = upload
    record.upload_id = body.upload_id
    await store.upsert_user(user.id, user.email, user.role)
    record = await store.create(record)
    await store.append_events(record.id, events)
    return await _detail(store, record)


@router.get("", response_model=Page)
async def list_campaigns(
    status: str | None = Query(default=None),
    limit: int = Query(default=20, le=100),
    store: Store = Depends(get_store),
    user: User = Depends(current_user),
):
    records = await store.list_campaigns(owner_id=user.id, status=status)
    return {"items": [CampaignSummary(**campaign_summary(r)) for r in records[:limit]], "next_cursor": None}


@router.get("/{campaign_id}", response_model=CampaignDetail)
async def get_campaign(record: CampaignRecord = Depends(load_campaign), store: Store = Depends(get_store)):
    return await _detail(store, record)


@router.post("/{campaign_id}/approve", response_model=CampaignDetail)
async def approve(
    body: Approve,
    record: CampaignRecord = Depends(load_campaign),
    store: Store = Depends(get_store),
    user: User = Depends(current_user),
    settings: Settings = Depends(get_settings),
):
    if not await store.get_flag("launches_enabled", True):
        raise ApiError(409, "LAUNCHES_DISABLED", "the admin kill switch is on")
    service = settings.default_service
    saved = await update_campaign(store, record.id, lambda r: commands.approve(r, user.id, body.spec_version, service))
    # One request can resolve into several campaigns: this one runs spec 0, siblings run the others.
    siblings = commands.spawn_siblings(saved, service)
    for sibling in siblings:
        await store.create(sibling)
        await store.append_events(
            sibling.id,
            [
                {
                    "type": "campaign.created",
                    "level": "info",
                    "message": f"campaign created from request {saved.session_id}",
                    "data": {"primary_campaign_id": saved.id},
                }
            ],
        )
    if siblings:
        ids = [s.id for s in siblings]
        saved = await update_campaign(store, record.id, lambda r: commands.link_siblings(r, ids))
    if saved.approved_spec is not None:
        await remember_approved_targets(store, saved.owner_id, saved.approved_spec.specs)
    return await _detail(store, saved)


@router.post("/{campaign_id}/decline", response_model=CampaignDetail)
async def decline(body: Reason, record: CampaignRecord = Depends(load_campaign), store: Store = Depends(get_store)):
    saved = await update_campaign(store, record.id, lambda r: commands.decline(r, body.reason))
    return await _detail(store, saved)


@router.post("/{campaign_id}/stop", status_code=202, response_model=CampaignDetail)
async def stop(body: Reason, record: CampaignRecord = Depends(load_campaign), store: Store = Depends(get_store)):
    saved = await update_campaign(store, record.id, lambda r: commands.request_stop(r, body.reason))
    return await _detail(store, saved)


@router.get("/{campaign_id}/events", response_model=EventPage)
async def events(
    after: int = Query(default=0, ge=0),
    limit: int = Query(default=200, le=1000),
    record: CampaignRecord = Depends(load_campaign),
    store: Store = Depends(get_store),
):
    items = await store.events_after(record.id, after, limit)
    return {"items": items, "last_seq": items[-1]["seq"] if items else after}


@router.get("/{campaign_id}/report")
async def report(record: CampaignRecord = Depends(load_campaign)) -> dict:
    if record.status == Status.ACTIVE or record.report is None:
        raise ApiError(409, "INVALID_STATE", "the report is available once the campaign has ended")
    # Recompute derived conclusions so pre-fix reports do not retain false bounds.
    return {**build_report(record), "generated_at": record.report.get("generated_at")}


@router.get("/{campaign_id}/group")
async def campaign_group(record: CampaignRecord = Depends(load_campaign), store: Store = Depends(get_store)):
    """All campaigns in this request, owner-scoped and without the list page limit."""
    records = await store.list_campaigns(owner_id=record.owner_id)
    members = sorted((r for r in records if r.session_id == record.session_id), key=lambda r: r.campaign_index)
    return {"session_id": record.session_id, "items": [
        {"campaign": campaign_detail(r),
         "experiments": [e.model_dump(mode="json") for e in sorted(r.experiments.values(), key=lambda e: e.iteration)]}
        for r in members
    ]}
