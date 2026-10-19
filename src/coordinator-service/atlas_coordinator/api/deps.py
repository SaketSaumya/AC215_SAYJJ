"""Shared FastAPI dependencies: settings, store, current user, campaign loading and safe updates."""

from collections.abc import Callable
from typing import Any

from fastapi import Depends, Header, Request
from pydantic import BaseModel

from atlas_coordinator.api.errors import ApiError
from atlas_coordinator.config import Settings
from atlas_coordinator.store.base import DocumentStore, StaleRecord, Store
from atlas_coordinator.workflow.models import CampaignRecord


class User(BaseModel):
    id: str
    email: str
    role: str = "user"  # user | admin


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_store(request: Request) -> Store:
    return request.app.state.store


def get_documents(request: Request) -> DocumentStore:
    return request.app.state.documents


def current_user(
    settings: Settings = Depends(get_settings),
    x_dev_user: str | None = Header(default=None),
    x_dev_role: str | None = Header(default=None),
) -> User:
    """MS2 development sign-in: one seeded user. X-Dev-User / X-Dev-Role headers simulate other users in tests.

    Real sign-in (sessions, Google ID tokens) replaces this dependency later without changing the routers.
    """
    user_id = x_dev_user or settings.dev_user_id
    email = settings.dev_user_email if user_id == settings.dev_user_id else f"{user_id}@atlas.local"
    return User(id=user_id, email=email, role=x_dev_role or settings.dev_user_role)


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise ApiError(403, "FORBIDDEN", "admin only")
    return user


async def load_campaign(
    campaign_id: str, store: Store = Depends(get_store), user: User = Depends(current_user)
) -> CampaignRecord:
    record = await store.get(campaign_id)
    if record is None:
        raise ApiError(404, "NOT_FOUND", f"campaign {campaign_id} not found")
    if record.owner_id != user.id and user.role != "admin":
        raise ApiError(403, "FORBIDDEN", "not your campaign")
    return record


async def update_campaign(
    store: Store, campaign_id: str, change: Callable[[CampaignRecord], list[dict[str, Any]]], attempts: int = 5
) -> CampaignRecord:
    """Read, apply a command, save with optimistic concurrency; retries if the workflow saved in between."""
    for _ in range(attempts):
        record = await store.get(campaign_id)
        if record is None:
            raise ApiError(404, "NOT_FOUND", f"campaign {campaign_id} not found")
        version = record.row_version
        events = change(record)
        try:
            saved = await store.save(record, expected_version=version)
        except StaleRecord:
            continue
        if events:
            await store.append_events(campaign_id, events)
        return saved
    raise ApiError(409, "CONFLICT", "campaign is busy; try again")
