"""content staff took down, so that a successful appeal can put it back (moderation/content.py)

Revision ID: 4b9e27d1c0f8
Revises: e83b51f0a9c6
Create Date: 2026-12-25
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "4b9e27d1c0f8"
down_revision = "e83b51f0a9c6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "moderation_removed",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("target_kind", sa.String(length=24), nullable=False),
        sa.Column("target_id", sa.String(length=128), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=True),
        sa.Column("report_id", sa.String(length=64), nullable=False),
        sa.Column("sealed", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("restored_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    for name in ("target_id", "user_id", "report_id", "expires_at"):
        op.create_index(f"ix_moderation_removed_{name}", "moderation_removed", [name])


def downgrade() -> None:
    op.drop_table("moderation_removed")
