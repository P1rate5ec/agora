"""how each stored feed vector was made (feed/vectors.py)

Revision ID: c4a7e19d5b30
Revises: 981d4291d57e
Create Date: 2026-12-25
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c4a7e19d5b30"
down_revision = "981d4291d57e"
branch_labels = None
depends_on = None

_TABLES = ("feed_posts", "feed_dead_ends")


def upgrade() -> None:
    for table in _TABLES:
        op.add_column(table, sa.Column("embed_sig", sa.String(length=160), nullable=True))


def downgrade() -> None:
    for table in _TABLES:
        with op.batch_alter_table(table) as batch:
            batch.drop_column("embed_sig")
