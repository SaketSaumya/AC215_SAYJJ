"""Store interface for campaign state and events.

MemoryStore implements it for development and tests. A Postgres implementation (shared/persistence) will implement
the same methods, mapping CampaignRecord onto the tables in docs/design/database.md.
"""

from datetime import datetime
from typing import Any, Protocol

from atlas_coordinator.workflow.models import CampaignRecord


class StaleRecord(Exception):
    """The record changed since it was read (optimistic concurrency on row_version)."""


class Store(Protocol):
    async def create(self, record: CampaignRecord) -> CampaignRecord: ...

    async def get(self, campaign_id: str) -> CampaignRecord | None: ...

    async def list_campaigns(self, owner_id: str | None = None, status: str | None = None) -> list[CampaignRecord]: ...

    async def save(self, record: CampaignRecord, expected_version: int) -> CampaignRecord: ...

    async def claim_next(self, worker_id: str, now: datetime, lease_seconds: float) -> CampaignRecord | None: ...

    async def release(self, campaign_id: str, worker_id: str) -> None: ...

    async def append_events(self, campaign_id: str, events: list[dict[str, Any]]) -> int: ...

    async def events_after(self, campaign_id: str, after: int = 0, limit: int = 200) -> list[dict[str, Any]]: ...

    async def get_flag(self, key: str, default: Any = None) -> Any: ...

    async def set_flag(self, key: str, value: Any) -> None: ...
