"""account: "appear in search" privacy toggle (on by default; off hides the member from people search).
Expand-only: one column with a server default.

Revision ID: a7c3e9f1b2d4
Revises: 419bb7264595
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a7c3e9f1b2d4"
down_revision = "419bb7264595"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("account_privacy") as batch:
        batch.add_column(sa.Column("appear_in_search", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    with op.batch_alter_table("account_privacy") as batch:
        batch.drop_column("appear_in_search")
