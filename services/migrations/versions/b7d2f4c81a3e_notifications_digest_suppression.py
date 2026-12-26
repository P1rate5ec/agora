"""notifications: how often a member wants the digest, and the addresses Agora must stop writing to

Revision ID: b7d2f4c81a3e
Revises: 0b5e7a1c9d24
Create Date: 2026-12-25
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b7d2f4c81a3e"
down_revision = "0b5e7a1c9d24"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("notifications_preferences",
                  sa.Column("digest_every", sa.String(length=8), server_default="daily", nullable=False))
    op.create_table(
        "notifications_mail_suppressions",
        sa.Column("address_hash", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.String(length=12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("address_hash", name="uq_notifications_mail_suppressions_address_hash"),
    )


def downgrade() -> None:
    op.drop_table("notifications_mail_suppressions")
    with op.batch_alter_table("notifications_preferences") as batch:
        batch.drop_column("digest_every")
