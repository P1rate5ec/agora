"""account: age holds (the founder 2026-12-12: adults-only for now, AGORA_MIN_AGE). Expand-only: a new table; the worker job
account.apply_age_holds fills it.

Revision ID: c8e2a4f6b1d9
Revises: f9d1b3e5a7c2
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c8e2a4f6b1d9"
down_revision = "f9d1b3e5a7c2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "account_age_holds",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("prior_status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_account_age_holds_user_id", "account_age_holds", ["user_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_account_age_holds_user_id", table_name="account_age_holds")
    op.drop_table("account_age_holds")
