"""favorloops: notes between loop members, and when a loop started

Revision ID: f1a7c3e95b20
Revises: a9c4e2d7b501
Create Date: 2026-12-25
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f1a7c3e95b20"
down_revision: str | None = "a9c4e2d7b501"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("favorloops_loops", sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True))
    # Loops already on or finished keep showing names; their last change is the best start time we have.
    op.execute("UPDATE favorloops_loops SET activated_at = updated_at WHERE status IN ('active', 'completed')")
    op.create_table(
        "favorloops_messages",
        sa.Column("loop_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_favorloops_messages_loop_id", "favorloops_messages", ["loop_id"])
    op.create_index("ix_favorloops_messages_user_id", "favorloops_messages", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_favorloops_messages_user_id", table_name="favorloops_messages")
    op.drop_index("ix_favorloops_messages_loop_id", table_name="favorloops_messages")
    op.drop_table("favorloops_messages")
    op.drop_column("favorloops_loops", "activated_at")
