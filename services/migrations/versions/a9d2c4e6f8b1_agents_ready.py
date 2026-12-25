"""agents: briefs, room seats and transcripts, rate-limit rows, sealed chat keys. Expand-only.

Revision ID: a9d2c4e6f8b1
Revises: b8c1e5f7a2d4
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agora.core.db import JSONType

revision = "a9d2c4e6f8b1"
down_revision = "b8c1e5f7a2d4"
branch_labels = None
depends_on = None


def _stamps() -> list[sa.Column]:
    return [sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False)]


def upgrade() -> None:
    op.create_table(
        "agents_briefs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("owner_id", sa.String(length=64), nullable=False),
        sa.Column("period", sa.String(length=16), nullable=False),
        sa.Column("group_ids", JSONType, nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        *_stamps(),
    )
    op.create_index("ix_agents_briefs_owner_id", "agents_briefs", ["owner_id"])
    op.create_table(
        "agents_room_seats",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("group_id", sa.String(length=64), nullable=False),
        sa.Column("owner_id", sa.String(length=64), nullable=False),
        sa.Column("agent_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        *_stamps(),
        sa.UniqueConstraint("group_id", "agent_id", name="uq_agents_room_seats_agent"),
    )
    for col in ("group_id", "owner_id", "agent_id", "status"):
        op.create_index(f"ix_agents_room_seats_{col}", "agents_room_seats", [col])
    op.create_table(
        "agents_rate_hits",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_agents_rate_hits_key_at", "agents_rate_hits", ["key", "created_at"])
    op.add_column("agents_agents", sa.Column("api_key_enc", sa.Text(), nullable=False, server_default=""))
    op.add_column("agents_prescreens", sa.Column("error", sa.String(length=300), nullable=False, server_default=""))
    op.add_column("agents_rooms", sa.Column("turns", JSONType, nullable=False, server_default="[]"))
    op.add_column("agents_rooms", sa.Column("error", sa.String(length=300), nullable=False, server_default=""))
    op.add_column("agents_rooms", sa.Column("running_until", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for col in ("running_until", "error", "turns"):
        op.drop_column("agents_rooms", col)
    op.drop_column("agents_prescreens", "error")
    op.drop_column("agents_agents", "api_key_enc")
    for table in ("agents_rate_hits", "agents_room_seats", "agents_briefs"):
        op.drop_table(table)
