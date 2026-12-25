"""payments: chargebacks, payment references, plan cancellation, how a share was settled, pool requests.
Expand-only: nullable columns or columns with a server default; one index.

Revision ID: a7d2f4c6e8b1
Revises: b8c1e5f7a2d4
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a7d2f4c6e8b1"
down_revision = "b8c1e5f7a2d4"
branch_labels = None
depends_on = None

_TEXT = {"nullable": False, "server_default": ""}
def _added() -> dict[str, list[sa.Column]]:
    return {
        "payments_checkouts": [
            sa.Column("payment_ref", sa.String(200), **_TEXT),
            sa.Column("disputed_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("dispute_state", sa.String(16), **_TEXT)],
        "payments_webhook_inbox": [
            sa.Column("payment_ref", sa.String(200), **_TEXT),
            sa.Column("detail", sa.String(128), **_TEXT)],
        "payments_split_plans": [sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True)],
        "payments_contribution_requests": [
            sa.Column("last_reminded_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("paid_via", sa.String(80), **_TEXT),
            sa.Column("pool_requested_by", sa.String(64), nullable=True),
            sa.Column("pool_requested_at", sa.DateTime(timezone=True), nullable=True)],
    }


def upgrade() -> None:
    for table, cols in _added().items():
        for col in cols:
            op.add_column(table, col)
    op.create_index("ix_payments_checkouts_payment_ref", "payments_checkouts", ["payment_ref"])


def downgrade() -> None:
    op.drop_index("ix_payments_checkouts_payment_ref", table_name="payments_checkouts")
    for table, cols in reversed(_added().items()):
        with op.batch_alter_table(table) as batch:
            for col in reversed(cols):
                batch.drop_column(col.name)
