"""In-memory store for development and tests. State is lost on restart; use the Postgres store for real runs."""

import asyncio
from datetime import datetime, timedelta
from typing import Any

from atlas_coordinator.store.base import StaleRecord
from atlas_coordinator.util import utcnow
from atlas_coordinator.workflow.models import CampaignRecord
from atlas_coordinator.workflow.phases import Phase, WORKING_PHASES


class MemoryStore:
    def __init__(self) -> None:
        self._records: dict[str, CampaignRecord] = {}
        self._events: dict[str, list[dict[str, Any]]] = {}
        self._flags: dict[str, Any] = {"launches_enabled": True}
        self._seq = 0
        self._lock = asyncio.Lock()

    async def create(self, record: CampaignRecord) -> CampaignRecord:
        async with self._lock:
            self._records[record.id] = record.model_copy(deep=True)
            self._events.setdefault(record.id, [])
            return record.model_copy(deep=True)

    async def get(self, campaign_id: str) -> CampaignRecord | None:
        record = self._records.get(campaign_id)
        return record.model_copy(deep=True) if record else None

    async def list_campaigns(self, owner_id: str | None = None, status: str | None = None) -> list[CampaignRecord]:
        records = [
            r
            for r in self._records.values()
            if (owner_id is None or r.owner_id == owner_id) and (status is None or r.status.value == status)
        ]
        return [r.model_copy(deep=True) for r in sorted(records, key=lambda r: r.created_at, reverse=True)]

    async def save(self, record: CampaignRecord, expected_version: int) -> CampaignRecord:
        async with self._lock:
            current = self._records.get(record.id)
            if current is None or current.row_version != expected_version:
                raise StaleRecord(record.id)
            stored = record.model_copy(deep=True)
            stored.row_version = expected_version + 1
            self._records[record.id] = stored
            return stored.model_copy(deep=True)

    async def claim_next(self, worker_id: str, now: datetime, lease_seconds: float) -> CampaignRecord | None:
        async with self._lock:
            candidates = [
                r
                for r in self._records.values()
                if (r.phase in WORKING_PHASES or (r.stop_requested_at and r.phase != Phase.DONE))
                and r.next_run_at <= now
                and (r.lease_owner is None or (r.lease_expires_at and r.lease_expires_at < now))
            ]
            if not candidates:
                return None
            record = min(candidates, key=lambda r: r.next_run_at)
            record.lease_owner = worker_id
            record.lease_expires_at = now + timedelta(seconds=lease_seconds)
            return record.model_copy(deep=True)

    async def release(self, campaign_id: str, worker_id: str) -> None:
        async with self._lock:
            record = self._records.get(campaign_id)
            if record and record.lease_owner == worker_id:
                record.lease_owner = record.lease_expires_at = None

    async def append_events(self, campaign_id: str, events: list[dict[str, Any]]) -> int:
        async with self._lock:
            log = self._events.setdefault(campaign_id, [])
            for event in events:
                self._seq += 1
                log.append({"seq": self._seq, "campaign_id": campaign_id, "ts": utcnow().isoformat(), **event})
            return self._seq

    async def events_after(self, campaign_id: str, after: int = 0, limit: int = 200) -> list[dict[str, Any]]:
        return [e for e in self._events.get(campaign_id, []) if e["seq"] > after][:limit]

    async def get_flag(self, key: str, default: Any = None) -> Any:
        return self._flags.get(key, default)

    async def set_flag(self, key: str, value: Any) -> None:
        self._flags[key] = value
