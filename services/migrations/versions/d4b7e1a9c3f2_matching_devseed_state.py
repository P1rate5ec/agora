"""matching: test-only seed snapshots in the database (matching/devseed.py --remove works from any container).
Expand-only: a new table.

Revision ID: d4b7e1a9c3f2
Revises: c8e2a4f6b1d9
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "d4b7e1a9c3f2"
down_revision = "c8e2a4f6b1d9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "matching_devseed_state",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("snapshot", agora.core.db.JSONType(), nullable=False),
        sa.Column("syncs", agora.core.db.JSONType(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_matching_devseed_state_user_id", "matching_devseed_state", ["user_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_matching_devseed_state_user_id", table_name="matching_devseed_state")
    op.drop_table("matching_devseed_state")
