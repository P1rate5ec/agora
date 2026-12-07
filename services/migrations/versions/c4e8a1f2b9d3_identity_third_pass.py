"""Identity lane, third-pass audit: clear unproven age flags (N5) and add the sign-in event feed table (N16).

N5: migration a9e13c0b7f21 copied the old bare "I am an adult" claim (POST /confirm-adult before audit C1) into
age_checked, and the check is write-once, so those accounts stayed adult for good. No column says where a flag came
from. The only proof that a flag came from the birth-date check is a `user.age_checked` event in event_log
(published only by agegate.confirm_age; kept AGORA_EVENT_RETENTION_DAYS). Every other human account gets both
flags cleared and simply does the one-time check again at next sign-in (the web and phone apps send members with
age_checked=false to the age step). Only test accounts exist (2026-12-07), so this is safe. Agents are untouched.
Downgrade cannot restore the cleared flags (they were unprovable); it only drops the new table.

Revision ID: c4e8a1f2b9d3
Revises: e1f2a3b4c5d6
"""
from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op

from agora.core.db import JSONType

revision = "c4e8a1f2b9d3"
down_revision = "e1f2a3b4c5d6"
branch_labels = None
depends_on = None


def _proven_user_ids(conn: sa.Connection) -> set[str]:
    out: set[str] = set()
    for (payload,) in conn.execute(sa.text("SELECT payload FROM event_log WHERE type = 'user.age_checked'")):
        data = json.loads(payload) if isinstance(payload, str | bytes) else payload
        if isinstance(data, dict) and data.get("user_id"):
            out.add(str(data["user_id"]))
    return out


def upgrade() -> None:
    conn = op.get_bind()
    proven = _proven_user_ids(conn)
    rows = conn.execute(sa.text("SELECT id FROM users WHERE is_agent = :f AND (age_checked = :t OR adult_confirmed = :t)"),
                        {"t": True, "f": False}).scalars().all()
    reset = [uid for uid in rows if uid not in proven]
    for uid in reset:
        conn.execute(sa.text("UPDATE users SET age_checked = :f, adult_confirmed = :f WHERE id = :id"),
                     {"f": False, "id": uid})
    op.create_table(
        "security_event_feeds",
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("cursor_ms", sa.BigInteger(), nullable=False),
        sa.Column("seen_ids", JSONType(), nullable=False),
        sa.Column("last_ok_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=120), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source"),
    )


def downgrade() -> None:
    op.drop_table("security_event_feeds")
