"""ideamarket: the secret code that blinds an idea's fingerprint. Expand-only; existing rows keep NULL.

Revision ID: e6b8d4fa2c53
Revises: d5a7c3e91b42
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e6b8d4fa2c53"
down_revision = "d5a7c3e91b42"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ideamarket_ideas", sa.Column("salt_enc", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("ideamarket_ideas", "salt_enc")
