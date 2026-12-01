"""PostgreSQL tables (SQLAlchemy Core). The migrations in migrations/versions create exactly these.

MS2 keeps each campaign as one JSONB document (`campaigns.state`) next to the columns the coordinator filters, sorts
and locks on (docs/design/decisions.md D15). Per-experiment documents live in MongoDB (documents.py).
"""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()

TS = DateTime(timezone=True)

users = Table(
    "users",
    metadata,
    Column("id", Text, primary_key=True),  # "dev-user" in development; "google:<sub>" for Google accounts
    Column("email", Text, nullable=False, unique=True),
    Column("display_name", Text),
    Column("role", Text, nullable=False, server_default="user"),  # user | admin; for the record (config decides)
    Column("auth_provider", Text, nullable=False, server_default="dev"),  # dev | google
    Column("auth_subject", Text),
    Column("hosted_domain", Text),  # the Google Workspace domain (`hd`), refreshed at each sign-in
    Column("created_at", TS, nullable=False, server_default=func.now()),
    UniqueConstraint("auth_provider", "auth_subject", name="uq_users_auth"),
)

user_sessions = Table(  # only the token's SHA-256 is stored
    "user_sessions",
    metadata,
    Column("id", Text, primary_key=True),
    Column("user_id", Text, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("token_hash", Text, nullable=False, unique=True),
    Column("created_at", TS, nullable=False, server_default=func.now()),
    Column("expires_at", TS, nullable=False),
    Column("last_seen_at", TS, nullable=False, server_default=func.now()),  # for the idle timeout
    Column("revoked_at", TS),
    Index("ix_user_sessions_user_id", "user_id"),
)

platform_settings = Table(
    "platform_settings",
    metadata,
    Column("key", Text, primary_key=True),  # e.g. launches_enabled (kill switch)
    Column("value", JSONB, nullable=False),
    Column("updated_by", Text, ForeignKey("users.id", ondelete="SET NULL")),
    Column("updated_at", TS, nullable=False, server_default=func.now()),
)

targets = Table(
    "targets",
    metadata,
    Column("id", Text, primary_key=True),
    Column("owner_id", Text, ForeignKey("users.id", ondelete="SET NULL")),  # null: shared target
    Column("name", Text, nullable=False),
    Column("target", JSONB, nullable=False),  # atlas_contracts.campaign.Target
    Column("approved", Boolean, nullable=False, server_default=text("false")),
    Column("created_at", TS, nullable=False, server_default=func.now()),
)

campaigns = Table(
    "campaigns",
    metadata,
    Column("id", Text, primary_key=True),
    Column("owner_id", Text, ForeignKey("users.id"), nullable=False),
    Column("session_id", Text, nullable=False),
    Column("campaign_index", Integer, nullable=False, server_default="0"),
    Column("title", Text, nullable=False, server_default=""),
    Column("target", Text),  # image or URL, for lists
    Column("objective", Text),
    Column("status", Text, nullable=False),  # ACTIVE | FINISHED | FAILED | CANCELLED
    Column("phase", Text, nullable=False),
    Column("stop_reason", Text),
    Column("iteration", Integer, nullable=False, server_default="0"),
    Column("stop_requested_at", TS),
    Column("next_run_at", TS, nullable=False),
    Column("lease_owner", Text),
    Column("lease_expires_at", TS),
    Column("row_version", Integer, nullable=False, server_default="0"),
    Column("created_at", TS, nullable=False),
    Column("updated_at", TS, nullable=False),
    Column("finished_at", TS),
    Column("state", JSONB, nullable=False),  # the coordinator's CampaignRecord (without lease and version)
    Index("ix_campaigns_claim", "next_run_at", postgresql_where=text("status = 'ACTIVE'")),
    Index("ix_campaigns_owner_created", "owner_id", text("created_at DESC")),
    Index("ix_campaigns_session", "session_id"),
)

campaign_events = Table(
    "campaign_events",
    metadata,
    Column("seq", BigInteger, Identity(always=False), primary_key=True),  # the UI polls ?after=<seq>
    Column("campaign_id", Text, ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False),
    Column("ts", TS, nullable=False, server_default=func.now()),
    Column("type", Text, nullable=False),
    Column("level", Text, nullable=False, server_default="info"),
    Column("message", Text, nullable=False, server_default=""),
    Column("data", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Index("ix_campaign_events_campaign_seq", "campaign_id", "seq"),
)
