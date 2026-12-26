"""passport: withdraw and replace passports, spend currency, 64-bit amounts

Revision ID: a9c4e2d7b501
Revises: c0a7d3e9f152
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a9c4e2d7b501"
down_revision = "c0a7d3e9f152"
branch_labels = None
depends_on = None

AMOUNTS = (("passport_allowances", "per_tx_minor"), ("passport_allowances", "per_day_minor"),
           ("passport_allowances", "per_month_minor"), ("passport_spends", "amount_minor"))
INT_MAX = 2_147_483_647


def upgrade() -> None:
    for table, column in AMOUNTS:
        with op.batch_alter_table(table) as batch:
            batch.alter_column(column, existing_type=sa.Integer(), type_=sa.BigInteger(), existing_nullable=False)
    op.add_column("passport_spends", sa.Column("currency", sa.String(length=8), nullable=False, server_default=""))
    op.add_column("passport_spends", sa.Column("released_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("passport_prefs", sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("passport_prefs", sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True))
    # Escrow purposes name their currency ("escrow:dataset:USD"); the others stay "" (unknown, counted in every limit).
    code = "substr(purpose, length(purpose) - 2)"
    op.execute(f"UPDATE passport_spends SET currency = {code} "
               f"WHERE substr(purpose, 1, 7) = 'escrow\\:' AND {code} = upper({code})")


def downgrade() -> None:
    op.drop_column("passport_prefs", "valid_from")
    op.drop_column("passport_prefs", "withdrawn_at")
    op.drop_column("passport_spends", "released_at")
    op.drop_column("passport_spends", "currency")
    for table, column in AMOUNTS:
        op.execute(f"UPDATE {table} SET {column} = {INT_MAX} WHERE {column} > {INT_MAX}")
        with op.batch_alter_table(table) as batch:
            batch.alter_column(column, existing_type=sa.BigInteger(), type_=sa.Integer(), existing_nullable=False)
