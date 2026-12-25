"""passport: withdraw and replace passports, spend currency, 64-bit amounts

Revision ID: a9c4e2d7b501
Revises: b8c1e5f7a2d4
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a9c4e2d7b501"
down_revision = "b8c1e5f7a2d4"
branch_labels = None
depends_on = None

AMOUNTS = (("passport_allowances", "per_tx_minor"), ("passport_allowances", "per_day_minor"),
           ("passport_allowances", "per_month_minor"), ("passport_spends", "amount_minor"))
INT_MAX = 2_147_483_647


def upgrade() -> None:
    for table, column in AMOUNTS:
        op.alter_column(table, column, existing_type=sa.Integer(), type_=sa.BigInteger(), existing_nullable=False)
    op.add_column("passport_spends", sa.Column("currency", sa.String(length=8), nullable=False, server_default=""))
    op.add_column("passport_spends", sa.Column("released_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("passport_prefs", sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("passport_prefs", sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True))
    # Escrow purposes name their currency ("escrow:dataset:USD"); the others stay "" (unknown, counted in every limit).
    op.execute("UPDATE passport_spends SET currency = split_part(purpose, ':', 3) WHERE purpose ~ '^escrow:[a-z_]+:[A-Z]{3}$'")


def downgrade() -> None:
    op.drop_column("passport_prefs", "valid_from")
    op.drop_column("passport_prefs", "withdrawn_at")
    op.drop_column("passport_spends", "released_at")
    op.drop_column("passport_spends", "currency")
    for table, column in AMOUNTS:
        op.alter_column(table, column, existing_type=sa.BigInteger(), type_=sa.Integer(), existing_nullable=False,
                        postgresql_using=f"LEAST({column}, {INT_MAX})::integer")
