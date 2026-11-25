"""Storage interfaces of the coordinator.

- `Store`: campaign state, events, users, targets and platform settings. Transactional: PostgreSQL in real runs
  (store/postgres.py), MemoryStore for tests and quick local runs.
- `DocumentStore`: the evidence store. The runner mirrors each saved campaign's experiments, planning results,
  deployments and report into it (store/projection.py), and the engine reads the Planning Agent's history from it.
  MongoDB in real runs (store/mongo.py), MemoryDocuments for tests.

`ATLAS_STORE=database` selects PostgreSQL + MongoDB, `memory` (the default) the in-memory pair.
"""

from datetime import datetime
from typing import Any, Protocol

from atlas_contracts.planning import ExperimentSummary

from atlas_coordinator.workflow.models import CampaignRecord


class StaleRecord(Exception):
    """The record changed since it was read (optimistic concurrency on row_version)."""


class Store(Protocol):
    async def create(self, record: CampaignRecord) -> CampaignRecord: ...

    async def get(self, campaign_id: str) -> CampaignRecord | None: ...

    async def list_campaigns(self, owner_id: str | None = None, status: str | None = None) -> list[CampaignRecord]: ...

    async def save(self, record: CampaignRecord, expected_version: int) -> CampaignRecord: ...

    async def claim_next(self, worker_id: str, now: datetime, lease_seconds: float) -> CampaignRecord | None: ...

    async def renew(self, campaign_id: str, worker_id: str, expected_version: int,
                    now: datetime, lease_seconds: float) -> bool: ...

    async def release(self, campaign_id: str, worker_id: str) -> None: ...

    async def append_events(self, campaign_id: str, events: list[dict[str, Any]]) -> int: ...

    async def events_after(self, campaign_id: str, after: int = 0, limit: int = 200) -> list[dict[str, Any]]: ...

    async def get_flag(self, key: str, default: Any = None) -> Any: ...

    async def set_flag(self, key: str, value: Any) -> None: ...

    async def upsert_user(self, user_id: str, email: str, role: str = "user") -> None: ...

    async def list_targets(self, owner_id: str | None = None) -> list[dict[str, Any]]:
        """Shared targets plus `owner_id`'s own (all targets when owner_id is None)."""

    async def approve_target(self, entry: dict[str, Any]) -> str:
        """Record an approved target (atlas_coordinator.targets.approved_target) and return its id. A shared target
        with the same image is reused instead of creating a copy."""

    async def close(self) -> None: ...


class DocumentStore(Protocol):
    async def sync(self, record: CampaignRecord) -> None:
        """Upsert the campaign's experiment, planning, deployment and report documents (idempotent)."""

    async def history(self, campaign_id: str, limit: int = 20) -> list[ExperimentSummary]:
        """The campaign's earlier experiments, oldest first, as the Planning Agent receives them."""

    async def close(self) -> None: ...
