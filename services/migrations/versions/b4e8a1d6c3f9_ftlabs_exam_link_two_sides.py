"""ftlabs: an exam result linked to a model is confirmed by the other side

Revision ID: b4e8a1d6c3f9
Revises: d1f4b8c2a6e9
Create Date: 2026-12-25 22:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = "b4e8a1d6c3f9"
down_revision = "d1f4b8c2a6e9"
branch_labels = None
depends_on = None

T = "ftlabs_evals"


def upgrade() -> None:
    op.add_column(T, sa.Column("recorded_side", sa.String(8), nullable=False, server_default="group"))
    op.add_column(T, sa.Column("status", sa.String(12), nullable=False, server_default="waiting"))
    op.add_column(T, sa.Column("answered_by", sa.String(64), nullable=True))
    op.add_column(T, sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(T, sa.Column("answer_note", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    for name in ("answer_note", "answered_at", "answered_by", "status", "recorded_side"):
        op.drop_column(T, name)
