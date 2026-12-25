"""the member's own matching vector, which also counts their private imports (matching/textsim.py)

Revision ID: e83b51f0a9c6
Revises: c4a7e19d5b30
Create Date: 2026-12-25
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "e83b51f0a9c6"
down_revision = "c4a7e19d5b30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("matching_fingerprints", sa.Column("own_vector", agora.core.db.EmbeddingType(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("matching_fingerprints") as batch:
        batch.drop_column("own_vector")
