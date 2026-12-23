"""secondopinion: keep the passport spend reservation id so it can be given back

Revision ID: b4d7e1c90a12
Revises: a7c3e9f1b2d4
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b4d7e1c90a12"
down_revision = "a7c3e9f1b2d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("secondopinion_escalations", sa.Column("spend_id", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("secondopinion_escalations", "spend_id")
