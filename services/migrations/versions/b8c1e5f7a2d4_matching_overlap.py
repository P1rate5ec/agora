"""matching: may match cards name what two members both list (matching_overlap, matching/overlap.py). Expand-only.

Revision ID: b8c1e5f7a2d4
Revises: a4d7e2b9c6f3
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b8c1e5f7a2d4"
down_revision = "a4d7e2b9c6f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "matching_overlap",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("shown", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_matching_overlap_user_id", "matching_overlap", ["user_id"], unique=True)


def downgrade() -> None:
    op.drop_table("matching_overlap")
