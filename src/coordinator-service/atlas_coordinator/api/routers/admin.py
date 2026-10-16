"""Owner: Saumya. Admin kill switch and all users' campaigns."""

from fastapi import APIRouter, Depends

from atlas_coordinator.api.deps import User, get_store, require_admin, update_campaign
from atlas_coordinator.api.schemas import KillSwitch
from atlas_coordinator.api.views import campaign_summary
from atlas_coordinator.store.base import Store
from atlas_coordinator.workflow import commands
from atlas_coordinator.workflow.phases import Status

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/kill-switch")
async def get_kill_switch(store: Store = Depends(get_store), _: User = Depends(require_admin)) -> dict:
    return {"launches_enabled": await store.get_flag("launches_enabled", True)}


@router.put("/kill-switch")
async def set_kill_switch(body: KillSwitch, store: Store = Depends(get_store), _: User = Depends(require_admin)):
    await store.set_flag("launches_enabled", body.launches_enabled)
    stopped = 0
    if not body.launches_enabled:  # stop every active campaign
        for record in await store.list_campaigns(status=Status.ACTIVE.value):
            await update_campaign(store, record.id, lambda r: commands.request_stop(r, body.reason or "kill switch"))
            stopped += 1
    return {"launches_enabled": body.launches_enabled, "stopped_campaigns": stopped}


@router.get("/campaigns")
async def all_campaigns(store: Store = Depends(get_store), _: User = Depends(require_admin)) -> dict:
    return {"items": [campaign_summary(r) for r in await store.list_campaigns()], "next_cursor": None}
