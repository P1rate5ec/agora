"""waitlist: how often the mail relay turned one address away for now, and when to try it again (waitlist/retry.py).
Expand-only: two columns on each of the two tables that are written to.

Revision ID: a4d7e2b9c6f3
Revises: 5f1d9ab37c20
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a4d7e2b9c6f3"
down_revision = "5f1d9ab37c20"
branch_labels = None
depends_on = None

TABLES = ("waitlist_entries", "waitlist_invites")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("tries", sa.Integer(), nullable=False, server_default="0"))
        op.add_column(table, sa.Column("next_try_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for table in TABLES:
        op.drop_column(table, "next_try_at")
        op.drop_column(table, "tries")
