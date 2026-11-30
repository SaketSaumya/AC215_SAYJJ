"""Owner: Saumya. Admin kill switch, all users' campaigns, and the running-endpoint allowlist."""

from fastapi import APIRouter, Depends, Request

from atlas_coordinator.api.deps import User, get_store, require_admin, update_campaign
from atlas_coordinator.api.errors import ApiError
from atlas_coordinator.api.schemas import AllowEndpoint, KillSwitch
from atlas_coordinator.clients.http import ServiceCallError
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


# ---------- running-endpoint allowlist ----------
# The harness keeps and enforces the list; these routes let an administrator see it and change the part added from
# ATLAS. Entries from ATLAS_ALLOWED_ENDPOINTS are shown with source "config" and can only be changed there.

def _harness_error(exc: ServiceCallError) -> ApiError:
    detail = exc.detail.get("detail") if isinstance(exc.detail, dict) else None
    if exc.status == 403:
        return ApiError(403, "ALLOWLIST_READ_ONLY",
                        detail or "the allowlist is managed in the deployment's configuration")
    if exc.status == 422:
        return ApiError(422, "INVALID_ENDPOINT", detail if isinstance(detail, str) else "the endpoint was not accepted")
    return ApiError(502, "HARNESS_UNAVAILABLE", "could not reach the endpoint allowlist")


@router.get("/endpoints")
async def endpoint_allowlist(request: Request, _: User = Depends(require_admin)) -> dict:
    try:
        reply = await request.app.state.gateway.call("endpoint_allowlist", campaign_id="-")
    except ServiceCallError as exc:
        raise _harness_error(exc) from exc
    return {"editable": bool(reply.get("editable")), "items": list(reply.get("items", []))}


@router.post("/endpoints", status_code=201)
async def allow_endpoint(body: AllowEndpoint, request: Request, user: User = Depends(require_admin)) -> dict:
    payload = {"url": body.url, "note": body.note, "added_by": user.email}
    try:
        entry = await request.app.state.gateway.call("add_allowed_endpoint", payload, campaign_id="-")
    except ServiceCallError as exc:
        raise _harness_error(exc) from exc
    return entry.model_dump(mode="json")


@router.delete("/endpoints")
async def remove_endpoint(origin: str, request: Request, user: User = Depends(require_admin)) -> dict:
    payload = {"origin": origin, "removed_by": user.email}
    try:
        await request.app.state.gateway.call("remove_allowed_endpoint", payload, campaign_id="-")
    except ServiceCallError as exc:
        raise _harness_error(exc) from exc
    return {"removed": origin}


# ---------- sessions ----------

@router.delete("/users/{user_id}/sessions")
async def revoke_user_sessions(user_id: str, request: Request, admin: User = Depends(require_admin)) -> dict:
    """Sign a user out everywhere (Google sign-in). Their next request needs a new sign-in."""
    if request.app.state.settings.auth_mode != "google":
        raise ApiError(404, "NOT_FOUND", "sessions exist only with Google sign-in")
    revoked = await request.app.state.sign_in.revoke_user(user_id, by=admin.id)
    return {"user_id": user_id, "revoked_sessions": revoked}
