"""feed: short-lived For you snapshots (stable cursor paging)

Revision ID: a7c1e9f3b2d4
Revises: f1e2d3c4b5a6
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agora.core.db import JSONType

revision = "a7c1e9f3b2d4"
down_revision = "f1e2d3c4b5a6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "feed_foryou_snapshots",
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("items", JSONType(), nullable=False),
        sa.Column("meta", JSONType(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_feed_foryou_snapshots_user_id"), "feed_foryou_snapshots", ["user_id"], unique=True)
    op.create_index(op.f("ix_feed_foryou_snapshots_expires_at"), "feed_foryou_snapshots", ["expires_at"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_feed_foryou_snapshots_expires_at"), table_name="feed_foryou_snapshots")
    op.drop_index(op.f("ix_feed_foryou_snapshots_user_id"), table_name="feed_foryou_snapshots")
    op.drop_table("feed_foryou_snapshots")
