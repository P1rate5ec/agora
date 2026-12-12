"""reputation: awards.delivered (review M2: an award to someone who muted or restricted the giver is accepted but never
delivered). Expand-only: a new column with a server default; existing awards stay delivered.

Revision ID: f9d1b3e5a7c2
Revises: e7c3a9d5b1f2
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f9d1b3e5a7c2"
down_revision = "e7c3a9d5b1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reputation_awards", sa.Column("delivered", sa.Boolean(), server_default=sa.true(), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("reputation_awards") as batch:
        batch.drop_column("delivered")
