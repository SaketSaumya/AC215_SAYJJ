"""In-memory Store and DocumentStore for development and tests. State is lost on restart; set ATLAS_STORE=database
(PostgreSQL + MongoDB) for real runs. Both pairs implement the same interfaces (store/base.py)."""

import asyncio
import copy
from datetime import datetime, timedelta
from typing import Any

from atlas_contracts.planning import ExperimentSummary
from atlas_persistence.history import DEFAULT_LIMIT, summarize_all

from atlas_coordinator.store.base import EmailInUse, SessionUser, StaleRecord
from atlas_coordinator.store.projection import campaign_documents
from atlas_coordinator.util import utcnow
from atlas_coordinator.workflow.models import CampaignRecord
from atlas_coordinator.workflow.phases import Phase, WORKING_PHASES

# Same seed as the PostgreSQL migration (atlas_persistence/migrations/versions/0001_initial.py).
SEED_TARGETS = [
    {
        "id": "quickpizza",
        "owner_id": None,
        "name": "QuickPizza",
        "approved": True,
        "target": {
            "type": "docker_image",
            "image": "ghcr.io/grafana/quickpizza-local:latest",
            "port": 3333,
            "health_path": "/",
        },
    }
]


class MemoryStore:
    async def schema_revisions(self) -> None:
        return None

    def __init__(self) -> None:
        self._records: dict[str, CampaignRecord] = {}
        self._events: dict[str, list[dict[str, Any]]] = {}
        self._flags: dict[str, Any] = {"launches_enabled": True}
        self._users: dict[str, dict[str, Any]] = {}
        self._sessions: dict[str, dict[str, Any]] = {}  # by token hash
        self._targets: list[dict[str, Any]] = copy.deepcopy(SEED_TARGETS)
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
            # Fence a previous claimant even if it finishes after its lease has expired.
            record.row_version += 1
            record.lease_owner = worker_id
            record.lease_expires_at = now + timedelta(seconds=lease_seconds)
            return record.model_copy(deep=True)

    async def renew(self, campaign_id: str, worker_id: str, expected_version: int,
                    now: datetime, lease_seconds: float) -> bool:
        async with self._lock:
            record = self._records.get(campaign_id)
            if (record is None or record.lease_owner != worker_id or record.row_version != expected_version
                    or record.lease_expires_at is None or record.lease_expires_at <= now):
                return False
            record.lease_expires_at = now + timedelta(seconds=lease_seconds)
            return True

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

    async def upsert_user(self, user_id: str, email: str, role: str = "user") -> None:
        self._users[user_id] = {"id": user_id, "email": email, "role": role}

    async def upsert_google_user(self, subject: str, email: str, display_name: str | None,
                                 hosted_domain: str | None, role: str) -> str:
        user_id = f"google:{subject}"
        async with self._lock:
            if any(u["email"] == email and uid != user_id for uid, u in self._users.items()):
                raise EmailInUse(email)
            self._users[user_id] = {"id": user_id, "email": email, "display_name": display_name, "role": role,
                                    "auth_provider": "google", "auth_subject": subject,
                                    "hosted_domain": hosted_domain}
        return user_id

    async def create_session(self, session_id: str, user_id: str, token_hash: str, now: datetime,
                             expires_at: datetime) -> None:
        self._sessions[token_hash] = {"id": session_id, "user_id": user_id, "created_at": now,
                                      "expires_at": expires_at, "last_seen_at": now, "revoked_at": None}

    async def session_user(self, token_hash: str, now: datetime, idle: timedelta) -> SessionUser | None:
        session = self._sessions.get(token_hash)
        if (session is None or session["revoked_at"] is not None or session["expires_at"] <= now
                or session["last_seen_at"] <= now - idle):
            return None
        user = self._users.get(session["user_id"])
        if user is None:
            return None
        return SessionUser(user["id"], user["email"], user.get("hosted_domain"), session["last_seen_at"])

    async def touch_session(self, token_hash: str, now: datetime) -> None:
        if token_hash in self._sessions:
            self._sessions[token_hash]["last_seen_at"] = now

    async def revoke_session(self, token_hash: str, now: datetime) -> None:
        session = self._sessions.get(token_hash)
        if session and session["revoked_at"] is None:
            session["revoked_at"] = now

    async def revoke_user_sessions(self, user_id: str, now: datetime) -> int:
        live = [s for s in self._sessions.values() if s["user_id"] == user_id and s["revoked_at"] is None]
        for session in live:
            session["revoked_at"] = now
        return len(live)

    async def delete_old_sessions(self, before: datetime, limit: int = 100) -> int:
        old = [h for h, s in self._sessions.items()
               if s["expires_at"] < before or (s["revoked_at"] is not None and s["revoked_at"] < before)][:limit]
        for token_hash in old:
            del self._sessions[token_hash]
        return len(old)

    async def list_targets(self, owner_id: str | None = None) -> list[dict[str, Any]]:
        return [
            {key: copy.deepcopy(t[key]) for key in ("id", "name", "approved", "target")}
            for t in self._targets
            if owner_id is None or t["owner_id"] in (None, owner_id)
        ]

    async def approve_target(self, entry: dict[str, Any]) -> str:
        image = entry["target"]["image"]
        for t in self._targets:
            if t["owner_id"] is None and t["target"].get("image") == image:
                return t["id"]
        for t in self._targets:
            if t["id"] == entry["id"]:
                t.update(name=entry["name"], target=copy.deepcopy(entry["target"]), approved=True)
                return t["id"]
        self._targets.append({**copy.deepcopy(entry), "approved": True})
        return entry["id"]

    async def close(self) -> None:
        return None


class MemoryDocuments:
    """In-memory evidence store: the same documents the MongoDB store keeps, by collection and _id."""

    def __init__(self) -> None:
        self.collections: dict[str, dict[str, dict[str, Any]]] = {}

    async def sync(self, record: CampaignRecord) -> None:
        for collection, docs in campaign_documents(record).items():
            store = self.collections.setdefault(collection, {})
            for doc in docs:
                store[doc["_id"]] = copy.deepcopy(doc)

    async def history(self, campaign_id: str, limit: int = DEFAULT_LIMIT) -> list[ExperimentSummary]:
        docs = [d for d in self.collections.get("experiments", {}).values() if d["campaign_id"] == campaign_id]
        return summarize_all(docs, limit)

    async def close(self) -> None:
        return None
