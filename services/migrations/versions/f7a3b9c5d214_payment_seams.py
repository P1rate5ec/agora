"""surveys: a contested card payment; escrow: payments on their way back to a buyer; settleit: who knows the runner

Revision ID: f7a3b9c5d214
Revises: a4e7c2d91f36
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "f7a3b9c5d214"
down_revision = "a4e7c2d91f36"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("surveys_surveys") as b:
        b.add_column(sa.Column("payment_hold", sa.String(length=16), nullable=False, server_default=""))
    with op.batch_alter_table("settleit_disputes") as b:
        b.add_column(sa.Column("lab_known_by", agora.core.db.JSONType(), nullable=False, server_default="[]"))
    op.create_table(
        "escrow_returns",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("deal_id", sa.String(length=64), nullable=False),
        sa.Column("key", sa.String(length=200), nullable=False),
        sa.Column("hold_ref", sa.String(length=128), nullable=False),
        sa.Column("account", sa.String(length=128), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("provider_ref", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("key"),
    )
    for col in ("deal_id", "provider_ref", "status"):
        op.create_index(op.f(f"ix_escrow_returns_{col}"), "escrow_returns", [col], unique=False)


def downgrade() -> None:
    for col in ("status", "provider_ref", "deal_id"):
        op.drop_index(op.f(f"ix_escrow_returns_{col}"), table_name="escrow_returns")
    op.drop_table("escrow_returns")
    with op.batch_alter_table("settleit_disputes") as b:
        b.drop_column("lab_known_by")
    with op.batch_alter_table("surveys_surveys") as b:
        b.drop_column("payment_hold")
