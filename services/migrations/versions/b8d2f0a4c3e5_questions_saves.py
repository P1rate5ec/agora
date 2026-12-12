"""questions: private saves (bookmarks)

Revision ID: b8d2f0a4c3e5
Revises: a7c1e9f3b2d4
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b8d2f0a4c3e5"
down_revision = "a7c1e9f3b2d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "questions_saves",
        sa.Column("question_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("question_id", "user_id", name="uq_questions_save"),
    )
    op.create_index(op.f("ix_questions_saves_question_id"), "questions_saves", ["question_id"], unique=False)
    op.create_index(op.f("ix_questions_saves_user_id"), "questions_saves", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_questions_saves_user_id"), table_name="questions_saves")
    op.drop_index(op.f("ix_questions_saves_question_id"), table_name="questions_saves")
    op.drop_table("questions_saves")
