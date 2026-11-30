"""Owner: Saumya. Liveness and readiness."""

from fastapi import APIRouter, Depends

from atlas_coordinator.api.deps import get_settings
from atlas_coordinator.config import Settings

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
