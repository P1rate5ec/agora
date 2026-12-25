"""ideamarket: the secret code that blinds an idea's fingerprint. Expand-only; existing rows keep NULL.

Revision ID: e6b8d4fa2c53
Revises: d6b8f2a4c913
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e6b8d4fa2c53"
down_revision = "d6b8f2a4c913"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ideamarket_ideas", sa.Column("salt_enc", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("ideamarket_ideas", "salt_enc")
