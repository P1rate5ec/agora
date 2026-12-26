"""Escrow: Bitcoin payments kept in the database (PSBT and signatures, public data only) and dispute notes.

Additive: two new tables, no change to existing rows. A Bitcoin payment that was waiting in memory when this ships is
prepared again from the milestone's own amounts the first time someone opens it.

Revision ID: a9c4e2f7b1d8
Revises: c5e2b7a4d9f1
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agora.core.db import JSONType

revision = "a9c4e2f7b1d8"
down_revision = "c5e2b7a4d9f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "escrow_spends",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("deal_id", sa.String(64), nullable=False),
        sa.Column("milestone_ids", JSONType(), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("txid", sa.String(80), nullable=True),
        sa.Column("data", JSONType(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_escrow_spends_deal_id", "escrow_spends", ["deal_id"])
    op.create_index("ix_escrow_spends_status", "escrow_spends", ["status"])
    op.create_table(
        "escrow_dispute_notes",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("deal_id", sa.String(64), nullable=False),
        sa.Column("dispute_id", sa.String(64), nullable=False),
        sa.Column("author_id", sa.String(64), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("file_hashes", JSONType(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    for col in ("deal_id", "dispute_id", "author_id"):
        op.create_index(f"ix_escrow_dispute_notes_{col}", "escrow_dispute_notes", [col])


def downgrade() -> None:
    op.drop_table("escrow_dispute_notes")
    op.drop_table("escrow_spends")
