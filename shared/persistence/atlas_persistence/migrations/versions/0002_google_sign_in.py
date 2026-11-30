"""Google sign-in: the user's Workspace domain, session activity for the idle timeout, sessions by user.

Revision ID: 0002_google_sign_in
Revises: 0001_initial
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_google_sign_in"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column("users", sa.Column("hosted_domain", sa.Text))
    op.add_column(
        "user_sessions", sa.Column("last_seen_at", TS, nullable=False, server_default=sa.func.now())
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_user_sessions_user_id", table_name="user_sessions")
    op.drop_column("user_sessions", "last_seen_at")
    op.drop_column("users", "hosted_domain")
