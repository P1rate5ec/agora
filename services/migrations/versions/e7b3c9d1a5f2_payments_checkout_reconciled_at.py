"""payments: `payments_checkouts.reconciled_at`, so the reconcile job serves the longest-waiting checkout first.
Expand-only: one nullable column.

Revision ID: e7b3c9d1a5f2
Revises: c4e8a2d7f9b1
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e7b3c9d1a5f2"
down_revision = "c4e8a2d7f9b1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payments_checkouts", sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("payments_checkouts") as batch:
        batch.drop_column("reconciled_at")
