"""secondopinion: weekly cap and stored vector for experts. datafinder: per-card detail sharing, vector origin and quiet requests.

Revision ID: c5a9e2d7f104
Revises: c3f7a1d9e5c4
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agora.core.db import EmbeddingType

revision = "c5a9e2d7f104"
down_revision = "c3f7a1d9e5c4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("secondopinion_experts", sa.Column("weekly_cap", sa.Integer(), nullable=False, server_default="3"))
    op.add_column("secondopinion_experts", sa.Column("vector", EmbeddingType(), nullable=True))
    op.add_column("secondopinion_experts", sa.Column("vector_key", sa.String(length=64), nullable=False,
                                                     server_default=""))
    op.add_column("datafinder_cards", sa.Column("share_conditions", sa.Boolean(), nullable=False, server_default=sa.false()))
    # "" = made before card details became private: the module embeds those cards again before searching them
    op.add_column("datafinder_cards", sa.Column("vector_key", sa.String(length=64), nullable=False, server_default=""))
    op.add_column("datafinder_requests", sa.Column("quiet", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("datafinder_requests", "quiet")
    op.drop_column("datafinder_cards", "vector_key")
    op.drop_column("datafinder_cards", "share_conditions")
    op.drop_column("secondopinion_experts", "vector_key")
    op.drop_column("secondopinion_experts", "vector")
    op.drop_column("secondopinion_experts", "weekly_cap")
