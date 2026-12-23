"""Immediate e-mail notices (services/agora/modules/notifications/notices.py) and staff alerts
(services/agora/modules/staffaudit/alerts.py). Expand-only: two new tables and three nullable columns on the notification
preferences.

Revision ID: d5f9b3e8a0c2
Revises: c4e8a2d7f9b1
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d5f9b3e8a0c2"
down_revision = "c4e8a2d7f9b1"
branch_labels = None
depends_on = None

TABLE = "notifications_email_notices"
ALERTS = "staffaudit_alert_state"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(64), nullable=False),
        sa.Column("item_id", sa.String(64), nullable=True),
        sa.Column("actor_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{TABLE}_user_id", TABLE, ["user_id"])
    op.create_index(f"ix_{TABLE}_created_at", TABLE, ["created_at"])
    op.add_column("notifications_preferences", sa.Column("notice_last_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("notifications_preferences", sa.Column("list_seen_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("notifications_preferences", sa.Column("language", sa.String(2), nullable=True))
    op.create_table(
        ALERTS,
        sa.Column("name", sa.String(16), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )


def downgrade() -> None:
    op.drop_table(ALERTS)
    for column in ("language", "list_seen_at", "notice_last_sent_at"):
        op.drop_column("notifications_preferences", column)
    op.drop_table(TABLE)
