"""escrow: fee lines of card deals; payments: one-off payments that can be sent back. Expand-only.

Revision ID: d6b8f2a4c913
Revises: d5a7c3e91b42
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d6b8f2a4c913"
down_revision = "d5a7c3e91b42"
branch_labels = None
depends_on = None


def upgrade() -> None:
    when = sa.DateTime(timezone=True)
    op.create_table(
        "escrow_fees",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("deal_id", sa.String(64), nullable=False),
        sa.Column("milestone_id", sa.String(64), nullable=False),
        sa.Column("seller_id", sa.String(64), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("invoice_ref", sa.String(64), nullable=False),
        sa.Column("note", sa.String(500), nullable=False),
        sa.Column("changed_by", sa.String(64), nullable=True),
        sa.Column("changed_at", when, nullable=True),
        sa.Column("created_at", when, nullable=False),
        sa.Column("updated_at", when, nullable=False),
        sa.UniqueConstraint("milestone_id"),
    )
    for col in ("deal_id", "seller_id", "status"):
        op.create_index(f"ix_escrow_fees_{col}", "escrow_fees", [col])
    op.add_column("payments_checkouts", sa.Column("refund_requested_at", when, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("payments_checkouts") as batch:
        batch.drop_column("refund_requested_at")
    op.drop_table("escrow_fees")
