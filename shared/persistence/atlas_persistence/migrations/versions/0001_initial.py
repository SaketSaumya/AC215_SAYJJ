"""Initial schema: users, sessions, platform settings, targets, campaigns, campaign events; development seed data.

Revision ID: 0001_initial
Revises:
Create Date: 2026-10-18
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)

QUICKPIZZA = {
    "type": "docker_image",
    "image": "ghcr.io/grafana/quickpizza-local:latest",
    "port": 3333,
    "health_path": "/",
}


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("email", sa.Text, nullable=False, unique=True),
        sa.Column("display_name", sa.Text),
        sa.Column("role", sa.Text, nullable=False, server_default="user"),
        sa.Column("auth_provider", sa.Text, nullable=False, server_default="dev"),
        sa.Column("auth_subject", sa.Text),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("auth_provider", "auth_subject", name="uq_users_auth"),
    )
    op.create_table(
        "user_sessions",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("user_id", sa.Text, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.Text, nullable=False, unique=True),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("revoked_at", TS),
    )
    op.create_table(
        "platform_settings",
        sa.Column("key", sa.Text, primary_key=True),
        sa.Column("value", JSONB, nullable=False),
        sa.Column("updated_by", sa.Text, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "targets",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("owner_id", sa.Text, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("target", JSONB, nullable=False),
        sa.Column("approved", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "campaigns",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("owner_id", sa.Text, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("session_id", sa.Text, nullable=False),
        sa.Column("campaign_index", sa.Integer, nullable=False, server_default="0"),
        sa.Column("title", sa.Text, nullable=False, server_default=""),
        sa.Column("target", sa.Text),
        sa.Column("objective", sa.Text),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("phase", sa.Text, nullable=False),
        sa.Column("stop_reason", sa.Text),
        sa.Column("iteration", sa.Integer, nullable=False, server_default="0"),
        sa.Column("stop_requested_at", TS),
        sa.Column("next_run_at", TS, nullable=False),
        sa.Column("lease_owner", sa.Text),
        sa.Column("lease_expires_at", TS),
        sa.Column("row_version", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("finished_at", TS),
        sa.Column("state", JSONB, nullable=False),
    )
    op.create_index("ix_campaigns_claim", "campaigns", ["next_run_at"], postgresql_where=sa.text("status = 'ACTIVE'"))
    op.create_index("ix_campaigns_owner_created", "campaigns", ["owner_id", sa.text("created_at DESC")])
    op.create_index("ix_campaigns_session", "campaigns", ["session_id"])
    op.create_table(
        "campaign_events",
        sa.Column("seq", sa.BigInteger, sa.Identity(always=False), primary_key=True),
        sa.Column("campaign_id", sa.Text, sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ts", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("level", sa.Text, nullable=False, server_default="info"),
        sa.Column("message", sa.Text, nullable=False, server_default=""),
        sa.Column("data", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.create_index("ix_campaign_events_campaign_seq", "campaign_events", ["campaign_id", "seq"])

    # Development seed data (database.md §5): a user, an admin, QuickPizza as an approved target, launches enabled.
    users = sa.table("users", sa.column("id"), sa.column("email"), sa.column("display_name"), sa.column("role"))
    op.bulk_insert(
        users,
        [
            {"id": "dev-user", "email": "dev@atlas.local", "display_name": "Development user", "role": "user"},
            {"id": "admin", "email": "admin@atlas.local", "display_name": "Development admin", "role": "admin"},
        ],
    )
    targets = sa.table("targets", sa.column("id"), sa.column("name"), sa.column("target", JSONB), sa.column("approved"))
    op.bulk_insert(targets, [{"id": "quickpizza", "name": "QuickPizza", "target": QUICKPIZZA, "approved": True}])
    settings = sa.table("platform_settings", sa.column("key"), sa.column("value", JSONB))
    op.bulk_insert(settings, [{"key": "launches_enabled", "value": True}])


def downgrade() -> None:
    op.drop_index("ix_campaign_events_campaign_seq", table_name="campaign_events")
    op.drop_table("campaign_events")
    op.drop_index("ix_campaigns_session", table_name="campaigns")
    op.drop_index("ix_campaigns_owner_created", table_name="campaigns")
    op.drop_index("ix_campaigns_claim", table_name="campaigns")
    op.drop_table("campaigns")
    op.drop_table("targets")
    op.drop_table("platform_settings")
    op.drop_table("user_sessions")
    op.drop_table("users")
