"""Owner: Akul. Targets that may be tested: the `targets` table (PostgreSQL), seeded with QuickPizza by the first
migration; the in-memory store serves the same seed. Approving a campaign adds its container images to the user's
approved targets (atlas_coordinator.targets)."""

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request

from atlas_coordinator.api.deps import User, current_user, get_store
from atlas_coordinator.api.errors import ApiError
from atlas_coordinator.clients.http import ServiceCallError
from atlas_coordinator.store.base import Store
from atlas_coordinator.targets import approved_target

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/targets", tags=["targets"])


@router.get("")
async def list_targets(user: User = Depends(current_user), store: Store = Depends(get_store)) -> dict:
    return {"items": await store.list_targets(user.id), "next_cursor": None}


@router.get("/endpoints")
async def allowed_endpoints(request: Request, _: User = Depends(current_user)) -> dict:
    """Running endpoints an administrator has allowlisted (ATLAS_ALLOWED_ENDPOINTS on the harness): the only URLs
    the Running Endpoint source accepts."""
    try:
        reply = await request.app.state.gateway.call("allowed_endpoints", campaign_id="-")
    except ServiceCallError as exc:
        raise ApiError(502, "HARNESS_UNAVAILABLE", "could not read the endpoint allowlist") from exc
    return {"items": list(reply.get("items", [])), "next_cursor": None}


async def remember_approved_targets(store: Store, owner_id: str, specs: list[dict[str, Any]]) -> None:
    """Add each approved spec's container image to the owner's approved targets. The approval itself is already
    saved, so a failure here is logged rather than failing the request."""
    for spec in specs:
        entry = approved_target(owner_id, spec.get("target"))
        if entry is None:
            continue
        try:
            await store.approve_target(entry)
        except Exception:
            logger.warning("could not record approved target %s", entry["target"]["image"], exc_info=True)
