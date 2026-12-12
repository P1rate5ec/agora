"""feed: link state (a member's engine token was refused, reconnect needed)

Revision ID: f1e2d3c4b5a6
Revises: e5a1c9d3b7f2
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f1e2d3c4b5a6"
down_revision = "e5a1c9d3b7f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "feed_link_state",
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("needs_reconnect", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("reason", sa.String(length=24), nullable=False),
        sa.Column("marked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_feed_link_state_user_id"), "feed_link_state", ["user_id"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_feed_link_state_user_id"), table_name="feed_link_state")
    op.drop_table("feed_link_state")
