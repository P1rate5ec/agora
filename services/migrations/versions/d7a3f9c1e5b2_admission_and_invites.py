"""account: who was admitted, and which Terms version a member accepted. waitlist: invites.

Expand-only: three new tables. Every account that ever passed the sign-up check gets an admission row, so members who
joined before invites existed are never asked for one: the flags on the account, a paused (held) account, or, when staff
had reset the check, the recorded `user.age_checked` event or an existing chat or feed account. Accounts the previous
release admits while this rolls out have no row; the code reads their flags instead (account/admission.py).

Revision ID: d7a3f9c1e5b2
Revises: c4e8a2d7f9b1
"""
from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "d7a3f9c1e5b2"
down_revision = "c4e8a2d7f9b1"
branch_labels = None
depends_on = None


def _stamps() -> list[sa.Column]:
    return [sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False)]


def upgrade() -> None:
    admissions = op.create_table(
        "account_admissions",
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("via", sa.String(16), nullable=False),
        sa.Column("id", sa.String(64), nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_account_admissions_user_id", "account_admissions", ["user_id"], unique=True)
    op.create_table(
        "account_terms_acceptances",
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("version", sa.String(80), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "version", name="uq_account_terms_acceptances_user_version"),
    )
    op.create_index("ix_account_terms_acceptances_user_id", "account_terms_acceptances", ["user_id"])
    op.create_table(
        "waitlist_invites",
        sa.Column("entry_id", sa.String(64), nullable=True),
        sa.Column("lang", sa.String(5), nullable=False),
        sa.Column("delivery", sa.String(16), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=True),
        sa.Column("invited_by", sa.String(64), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_by", sa.String(64), nullable=True),
        sa.Column("id", sa.String(64), nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("entry_id"),
        sa.UniqueConstraint("code_hash"),
    )
    op.create_index("ix_waitlist_invites_delivery", "waitlist_invites", ["delivery"])
    op.create_index("ix_waitlist_invites_used_by", "waitlist_invites", ["used_by"])

    conn = op.get_bind()
    ids = conn.execute(sa.text(
        "SELECT u.id FROM users u WHERE u.is_agent = :f AND u.status <> 'deleted' AND (u.age_checked = :t "
        "OR u.adult_confirmed = :t OR u.zulip_user_id IS NOT NULL OR u.mastodon_account_id IS NOT NULL "
        "OR EXISTS (SELECT 1 FROM account_age_holds h WHERE h.user_id = u.id) "
        "OR u.id IN (SELECT e.payload ->> 'user_id' FROM event_log e WHERE e.type = 'user.age_checked'))"),
        {"t": True, "f": False}).scalars().all()
    now = datetime.now(UTC)
    for i in range(0, len(ids), 1000):
        op.bulk_insert(admissions, [{"id": uuid4().hex, "user_id": uid, "via": "existing", "created_at": now,
                                     "updated_at": now} for uid in ids[i:i + 1000]])


def downgrade() -> None:
    op.drop_table("waitlist_invites")
    op.drop_table("account_terms_acceptances")
    op.drop_table("account_admissions")
