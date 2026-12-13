"""matching: answers to the two matching questions (matching_answers). Expand-only: one new table, read only when
`AGORA_MATCHING_QUESTIONS=on`.

Revision ID: b5d9f3a7c1e4
Revises: a4c8e2f6b0d3
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "b5d9f3a7c1e4"
down_revision = "a4c8e2f6b0d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "matching_answers",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("offers", agora.core.db.JSONType(), nullable=False),
        sa.Column("wants", agora.core.db.JSONType(), nullable=False),
        sa.Column("levels", agora.core.db.JSONType(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_matching_answers_user_id", "matching_answers", ["user_id"], unique=True)


def downgrade() -> None:
    op.drop_table("matching_answers")
