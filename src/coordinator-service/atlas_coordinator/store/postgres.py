"""PostgreSQL Store (SQLAlchemy 2.0 Core + asyncpg). Tables: atlas_persistence.schema; migrate first with
`python -m atlas_persistence.migrate`.

Each campaign is one row: promoted columns the coordinator filters, sorts and locks on, plus the full CampaignRecord
as JSONB (`state`). The lease and `row_version` live only in columns. Claiming uses `FOR UPDATE SKIP LOCKED` and a
lease, so several coordinator replicas can share the work (docs/design/decisions.md D5).
"""

import json
from datetime import datetime, timedelta
from typing import Any

from alembic.migration import MigrationContext

from sqlalchemy import and_, delete, exc, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from atlas_persistence.schema import campaign_events, campaigns, platform_settings, targets, user_sessions, users

from atlas_coordinator.store.base import EmailInUse, SessionUser, StaleRecord
from atlas_coordinator.workflow.models import CampaignRecord
from atlas_coordinator.workflow.phases import Phase, WORKING_PHASES

_COLUMN_ONLY = {"lease_owner", "lease_expires_at", "row_version"}


def _json(value: Any) -> str:
    return json.dumps(value, default=str)


def _columns(record: CampaignRecord) -> dict[str, Any]:
    return {
        "owner_id": record.owner_id,
        "session_id": record.session_id,
        "campaign_index": record.campaign_index,
        "title": record.title,
        "target": record.spec_value("target.image") or record.spec_value("target.git.url")
        or record.spec_value("target.url"),
        "objective": record.spec_value("objective.type"),
        "status": record.status.value,
        "phase": record.phase.value,
        "stop_reason": record.stop_reason.value if record.stop_reason else None,
        "iteration": record.iteration,
        "stop_requested_at": record.stop_requested_at,
        "next_run_at": record.next_run_at,
        "lease_owner": record.lease_owner,
        "lease_expires_at": record.lease_expires_at,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
        "finished_at": record.finished_at,
        "state": record.model_dump(mode="json", exclude=_COLUMN_ONLY),
    }


def _record(row: Any) -> CampaignRecord:
    return CampaignRecord.model_validate(
        {
            **row.state,
            "lease_owner": row.lease_owner,
            "lease_expires_at": row.lease_expires_at,
            "row_version": row.row_version,
        }
    )


class PostgresStore:
    def __init__(self, url: str, *, engine: AsyncEngine | None = None) -> None:
        self.engine = engine or create_async_engine(
            url, pool_pre_ping=True, pool_size=5, max_overflow=5, json_serializer=_json
        )

    async def schema_revisions(self) -> tuple[str, ...]:
        async with self.engine.connect() as conn:
            return await conn.run_sync(lambda connection: MigrationContext.configure(connection).get_current_heads())

    async def create(self, record: CampaignRecord) -> CampaignRecord:
        async with self.engine.begin() as conn:
            # Campaigns reference users; development sign-in can introduce new user ids at any time.
            await conn.execute(
                insert(users)
                .values(id=record.owner_id, email=f"{record.owner_id}@atlas.local")
                .on_conflict_do_nothing()
            )
            await conn.execute(
                insert(campaigns).values(id=record.id, row_version=record.row_version, **_columns(record))
            )
        return record.model_copy(deep=True)

    async def get(self, campaign_id: str) -> CampaignRecord | None:
        async with self.engine.connect() as conn:
            row = (await conn.execute(select(campaigns).where(campaigns.c.id == campaign_id))).first()
        return _record(row) if row else None

    async def list_campaigns(self, owner_id: str | None = None, status: str | None = None) -> list[CampaignRecord]:
        query = select(campaigns).order_by(campaigns.c.created_at.desc())
        if owner_id is not None:
            query = query.where(campaigns.c.owner_id == owner_id)
        if status is not None:
            query = query.where(campaigns.c.status == status)
        async with self.engine.connect() as conn:
            rows = (await conn.execute(query)).all()
        return [_record(row) for row in rows]

    async def save(self, record: CampaignRecord, expected_version: int) -> CampaignRecord:
        statement = (
            update(campaigns)
            .where(campaigns.c.id == record.id, campaigns.c.row_version == expected_version)
            .values(row_version=expected_version + 1, **_columns(record))
            .returning(campaigns.c.row_version)
        )
        async with self.engine.begin() as conn:
            version = (await conn.execute(statement)).scalar_one_or_none()
        if version is None:
            raise StaleRecord(record.id)
        stored = record.model_copy(deep=True)
        stored.row_version = version
        return stored

    async def claim_next(self, worker_id: str, now: datetime, lease_seconds: float) -> CampaignRecord | None:
        candidate = (
            select(campaigns.c.id)
            .where(
                or_(
                    campaigns.c.phase.in_([phase.value for phase in WORKING_PHASES]),
                    and_(campaigns.c.stop_requested_at.is_not(None), campaigns.c.phase != Phase.DONE.value),
                ),
                campaigns.c.next_run_at <= now,
                or_(campaigns.c.lease_owner.is_(None), campaigns.c.lease_expires_at < now),
            )
            .order_by(campaigns.c.next_run_at)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        statement = (
            update(campaigns)
            .where(campaigns.c.id == candidate)
            .values(lease_owner=worker_id, lease_expires_at=now + timedelta(seconds=lease_seconds),
                    row_version=campaigns.c.row_version + 1)
            .returning(*campaigns.c)
        )
        async with self.engine.begin() as conn:
            row = (await conn.execute(statement)).first()
        return _record(row) if row else None

    async def renew(self, campaign_id: str, worker_id: str, expected_version: int,
                    now: datetime, lease_seconds: float) -> bool:
        statement = (
            update(campaigns)
            .where(campaigns.c.id == campaign_id, campaigns.c.lease_owner == worker_id,
                   campaigns.c.row_version == expected_version, campaigns.c.lease_expires_at > now)
            .values(lease_expires_at=now + timedelta(seconds=lease_seconds))
            .returning(campaigns.c.id)
        )
        async with self.engine.begin() as conn:
            return (await conn.execute(statement)).scalar_one_or_none() is not None

    async def release(self, campaign_id: str, worker_id: str) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(
                update(campaigns)
                .where(campaigns.c.id == campaign_id, campaigns.c.lease_owner == worker_id)
                .values(lease_owner=None, lease_expires_at=None)
            )

    async def append_events(self, campaign_id: str, events: list[dict[str, Any]]) -> int:
        if not events:
            return 0
        rows = [
            {
                "campaign_id": campaign_id,
                "type": e["type"],
                "level": e.get("level", "info"),
                "message": e.get("message", ""),
                "data": e.get("data") or {},
            }
            for e in events
        ]
        async with self.engine.begin() as conn:
            seqs = (await conn.execute(insert(campaign_events).values(rows).returning(campaign_events.c.seq))).scalars()
            return max(seqs)

    async def events_after(self, campaign_id: str, after: int = 0, limit: int = 200) -> list[dict[str, Any]]:
        query = (
            select(campaign_events)
            .where(campaign_events.c.campaign_id == campaign_id, campaign_events.c.seq > after)
            .order_by(campaign_events.c.seq)
            .limit(limit)
        )
        async with self.engine.connect() as conn:
            rows = (await conn.execute(query)).all()
        return [
            {
                "seq": row.seq,
                "campaign_id": row.campaign_id,
                "ts": row.ts.isoformat(),
                "type": row.type,
                "level": row.level,
                "message": row.message,
                "data": row.data,
            }
            for row in rows
        ]

    async def get_flag(self, key: str, default: Any = None) -> Any:
        async with self.engine.connect() as conn:
            value = (
                await conn.execute(select(platform_settings.c.value).where(platform_settings.c.key == key))
            ).scalar_one_or_none()
        return default if value is None else value

    async def set_flag(self, key: str, value: Any) -> None:
        statement = insert(platform_settings).values(key=key, value=value)
        statement = statement.on_conflict_do_update(
            index_elements=[platform_settings.c.key],
            set_={"value": statement.excluded.value, "updated_at": datetime.now().astimezone()},
        )
        async with self.engine.begin() as conn:
            await conn.execute(statement)

    async def upsert_user(self, user_id: str, email: str, role: str = "user") -> None:
        statement = insert(users).values(id=user_id, email=email, role=role)
        statement = statement.on_conflict_do_update(index_elements=[users.c.id], set_={"email": email, "role": role})
        try:
            async with self.engine.begin() as conn:
                await conn.execute(statement)
        except exc.IntegrityError:  # the email belongs to another development user id; keep the existing row
            pass

    async def upsert_google_user(self, subject: str, email: str, display_name: str | None,
                                 hosted_domain: str | None, role: str) -> str:
        user_id = f"google:{subject}"
        values = {"email": email, "display_name": display_name, "role": role, "hosted_domain": hosted_domain}
        statement = insert(users).values(id=user_id, auth_provider="google", auth_subject=subject, **values)
        statement = statement.on_conflict_do_update(index_elements=[users.c.id], set_=values)
        try:
            async with self.engine.begin() as conn:
                await conn.execute(statement)
        except exc.IntegrityError as error:  # users.email is unique: another user has this address
            raise EmailInUse(email) from error
        return user_id

    async def create_session(self, session_id: str, user_id: str, token_hash: str, now: datetime,
                             expires_at: datetime) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(user_sessions.insert().values(
                id=session_id, user_id=user_id, token_hash=token_hash, created_at=now, expires_at=expires_at,
                last_seen_at=now,
            ))

    async def session_user(self, token_hash: str, now: datetime, idle: timedelta) -> SessionUser | None:
        query = (
            select(users.c.id, users.c.email, users.c.hosted_domain, user_sessions.c.last_seen_at)
            .select_from(user_sessions.join(users, users.c.id == user_sessions.c.user_id))
            .where(
                user_sessions.c.token_hash == token_hash,
                user_sessions.c.revoked_at.is_(None),
                user_sessions.c.expires_at > now,
                user_sessions.c.last_seen_at > now - idle,
            )
        )
        async with self.engine.connect() as conn:
            row = (await conn.execute(query)).first()
        return SessionUser(row.id, row.email, row.hosted_domain, row.last_seen_at) if row else None

    async def touch_session(self, token_hash: str, now: datetime) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(
                update(user_sessions).where(user_sessions.c.token_hash == token_hash).values(last_seen_at=now)
            )

    async def revoke_session(self, token_hash: str, now: datetime) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(
                update(user_sessions)
                .where(user_sessions.c.token_hash == token_hash, user_sessions.c.revoked_at.is_(None))
                .values(revoked_at=now)
            )

    async def revoke_user_sessions(self, user_id: str, now: datetime) -> int:
        async with self.engine.begin() as conn:
            result = await conn.execute(
                update(user_sessions)
                .where(user_sessions.c.user_id == user_id, user_sessions.c.revoked_at.is_(None))
                .values(revoked_at=now)
            )
        return result.rowcount or 0

    async def delete_old_sessions(self, before: datetime, limit: int = 100) -> int:
        old = (
            select(user_sessions.c.id)
            .where(or_(user_sessions.c.expires_at < before, user_sessions.c.revoked_at < before))
            .limit(limit)
            .scalar_subquery()
        )
        async with self.engine.begin() as conn:
            result = await conn.execute(delete(user_sessions).where(user_sessions.c.id.in_(old)))
        return result.rowcount or 0

    async def list_targets(self, owner_id: str | None = None) -> list[dict[str, Any]]:
        query = select(targets.c.id, targets.c.name, targets.c.approved, targets.c.target).order_by(
            targets.c.created_at
        )
        if owner_id is not None:
            query = query.where(or_(targets.c.owner_id.is_(None), targets.c.owner_id == owner_id))
        async with self.engine.connect() as conn:
            rows = (await conn.execute(query)).all()
        return [{"id": r.id, "name": r.name, "approved": r.approved, "target": r.target} for r in rows]

    async def approve_target(self, entry: dict[str, Any]) -> str:
        shared = (
            select(targets.c.id)
            .where(targets.c.owner_id.is_(None), targets.c.target["image"].astext == entry["target"]["image"])
            .limit(1)
        )
        statement = insert(targets).values(**entry, approved=True)
        statement = statement.on_conflict_do_update(
            index_elements=[targets.c.id],
            set_={"name": entry["name"], "target": entry["target"], "approved": True},
        )
        async with self.engine.begin() as conn:
            existing = (await conn.execute(shared)).scalar()
            if existing is not None:
                return existing
            await conn.execute(statement)
        return entry["id"]

    async def close(self) -> None:
        await self.engine.dispose()
