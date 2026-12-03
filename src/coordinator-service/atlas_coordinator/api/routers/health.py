"""Owner: Saumya. Liveness and readiness."""

from fastapi import APIRouter, Depends, HTTPException

from atlas_coordinator.api.deps import get_settings, get_store
from atlas_coordinator.config import Settings
from atlas_coordinator.store.base import Store

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(settings: Settings = Depends(get_settings)) -> dict:
    return {
        "status": "ready",
        "stubbed_services": sorted(settings.stubbed),
        "workflow": settings.workflow_enabled,
        "auth_mode": settings.auth_mode,  # the public smoke test fails unless this is "google"
    }


@router.get("/readyz/campaigns")
async def active_campaigns(store: Store = Depends(get_store)) -> dict:
    """How many campaigns are running, for deployment checks (scripts/ci/deploy_gke.sh): a rollout restarts the
    harness, so it waits until this is 0. Needs no sign-in and gives only the count. Kept apart from /readyz, which
    probes poll and which must not depend on the database; nginx forwards only /readyz itself, so this is not public.
    """
    return {"active_campaigns": len(await store.list_campaigns(status="ACTIVE"))}


@router.get("/readyz/schema")
async def database_schema(store: Store = Depends(get_store)) -> dict:
    """Read-only release check. Kept separate from probes and not proxied by nginx.

    Return database revisions, not the running image's migration head: deployment
    compares these against the incoming release before updating any images.
    """
    try:
        revisions = await store.schema_revisions()
    except Exception:
        raise HTTPException(status_code=503, detail="Database schema revision is unavailable") from None
    if revisions is None:
        raise HTTPException(status_code=503, detail="Database-backed storage is required")
    return {"revisions": sorted(revisions)}
