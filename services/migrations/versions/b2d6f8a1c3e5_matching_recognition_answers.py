"""matching: the opt-out from being recognised by co-authors (matching_recognition) and two more optional answers
(matching_answers.importance, matching_answers.distance). Expand-only: one new table and two nullable columns.

Revision ID: b2d6f8a1c3e5
Revises: a7c3e9f1b2d4
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "b2d6f8a1c3e5"
down_revision = "a7c3e9f1b2d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "matching_recognition",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("recognised", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_matching_recognition_user_id", "matching_recognition", ["user_id"], unique=True)
    op.add_column("matching_answers", sa.Column("importance", agora.core.db.JSONType(), nullable=True))
    op.add_column("matching_answers", sa.Column("distance", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("matching_answers", "distance")
    op.drop_column("matching_answers", "importance")
    op.drop_table("matching_recognition")
