"""assists: count of corrections made before the receiver answered

Revision ID: a55157c0de01
Revises: a1f7c3d9e5b2
Create Date: 2026-12-25
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a55157c0de01"
down_revision = "a1f7c3d9e5b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("assists_assists", sa.Column("edits", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("assists_assists", "edits")
