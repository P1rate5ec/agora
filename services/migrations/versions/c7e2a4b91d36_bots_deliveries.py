"""bots: delivery outbox and log, members' message sharing, secret rotation overlap, review and stop states. Expand-only.

Revision ID: c7e2a4b91d36
Revises: c4d8b2f6a913
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c7e2a4b91d36"
down_revision = "c4d8b2f6a913"
branch_labels = None
depends_on = None

NEW_COLUMNS = ("webhook_secret_prev_enc", "webhook_secret_prev_until", "secret_rotated_at", "status_reason", "review_state",
               "failure_streak")


def _stamps() -> list[sa.Column]:
    return [sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False)]


def upgrade() -> None:
    op.add_column("bots_bots", sa.Column("webhook_secret_prev_enc", sa.String(length=500), nullable=True))
    op.add_column("bots_bots", sa.Column("webhook_secret_prev_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bots_bots", sa.Column("secret_rotated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bots_bots", sa.Column("status_reason", sa.String(length=40), server_default="", nullable=False))
    op.add_column("bots_bots", sa.Column("review_state", sa.String(length=16), server_default="not_checked", nullable=False))
    op.add_column("bots_bots", sa.Column("failure_streak", sa.Integer(), server_default="0", nullable=False))
    op.create_table(
        "bots_shares",
        sa.Column("group_id", sa.String(length=64), nullable=False),
        sa.Column("bot_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("group_id", "bot_id", "user_id", name="uq_bots_share"),
    )
    for col in ("group_id", "bot_id", "user_id"):
        op.create_index(f"ix_bots_shares_{col}", "bots_shares", [col])
    op.create_table(
        "bots_deliveries",
        sa.Column("bot_id", sa.String(length=64), nullable=False),
        sa.Column("source_key", sa.String(length=100), nullable=False),
        sa.Column("trigger", sa.String(length=16), nullable=False),
        sa.Column("group_id", sa.String(length=64), nullable=True),
        sa.Column("dm_id", sa.String(length=64), nullable=True),
        sa.Column("user_id", sa.String(length=64), nullable=True),
        sa.Column("payload_enc", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("problem", sa.String(length=40), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("reply", sa.String(length=16), nullable=False),
        sa.Column("noticed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=64), nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bot_id", "source_key", name="uq_bots_delivery_source"),
    )
    for col in ("bot_id", "group_id", "user_id", "status", "next_attempt_at"):
        op.create_index(f"ix_bots_deliveries_{col}", "bots_deliveries", [col])


def downgrade() -> None:
    op.drop_table("bots_deliveries")
    op.drop_table("bots_shares")
    for col in reversed(NEW_COLUMNS):
        op.drop_column("bots_bots", col)
