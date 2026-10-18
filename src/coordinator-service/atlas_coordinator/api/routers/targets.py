"""Owner: Akul. Targets that may be tested: the `targets` table (PostgreSQL), seeded with QuickPizza by the first
migration; the in-memory store serves the same seed."""

from fastapi import APIRouter, Depends

from atlas_coordinator.api.deps import User, current_user, get_store
from atlas_coordinator.store.base import Store

router = APIRouter(prefix="/api/v1/targets", tags=["targets"])


@router.get("")
async def list_targets(_: User = Depends(current_user), store: Store = Depends(get_store)) -> dict:
    return {"items": await store.list_targets(), "next_cursor": None}
