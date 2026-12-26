"""moderation: emergency freeze (end, earlier status, admin mark on moderation_actions) and kept evidence
(moderation_evidence). Expand-only.

Revision ID: e7a31c94d6b2
Revises: c4d7e2a9b153
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e7a31c94d6b2"
down_revision = "c4d7e2a9b153"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("moderation_actions", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("moderation_actions", sa.Column("prior_status", sa.String(length=16), nullable=True))
    op.add_column("moderation_actions", sa.Column("actor_is_admin", sa.Boolean(), nullable=True))
    op.create_index("ix_moderation_actions_expires_at", "moderation_actions", ["expires_at"])
    op.create_table(
        "moderation_evidence",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("report_id", sa.String(length=64), nullable=False),
        sa.Column("target_kind", sa.String(length=24), nullable=False),
        sa.Column("target_id", sa.String(length=128), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=True),
        sa.Column("trigger", sa.String(length=24), nullable=False),
        sa.Column("item_state", sa.String(length=16), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=True),
        sa.Column("sealed", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("extended", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_moderation_evidence_report_id", "moderation_evidence", ["report_id"], unique=True)
    for col in ("user_id", "digest", "expires_at"):
        op.create_index(f"ix_moderation_evidence_{col}", "moderation_evidence", [col])


def downgrade() -> None:
    op.drop_table("moderation_evidence")
    op.drop_index("ix_moderation_actions_expires_at", table_name="moderation_actions")
    for col in ("actor_is_admin", "prior_status", "expires_at"):
        op.drop_column("moderation_actions", col)
