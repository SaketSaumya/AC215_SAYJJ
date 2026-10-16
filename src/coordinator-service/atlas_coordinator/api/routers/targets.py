"""Owner: Akul. Targets that may be tested. Starter: one seeded approved target until the targets table exists."""

from fastapi import APIRouter, Depends

from atlas_coordinator.api.deps import User, current_user
from atlas_coordinator.clients.stubs import DEFAULT_TARGET

router = APIRouter(prefix="/api/v1/targets", tags=["targets"])

SEEDED_TARGETS = [
    {
        "id": "quickpizza",
        "name": "QuickPizza",
        "approved": True,
        "target": DEFAULT_TARGET,  # atlas_contracts.campaign.Target shape
    },
]


@router.get("")
async def list_targets(_: User = Depends(current_user)) -> dict:
    return {"items": SEEDED_TARGETS, "next_cursor": None}
