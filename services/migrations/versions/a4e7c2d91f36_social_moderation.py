"""tickles: reported items for the staff queue; settleit: reports and take-down of published records

Revision ID: a4e7c2d91f36
Revises: d5a7c3e91b42
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a4e7c2d91f36"
down_revision = "d5a7c3e91b42"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tickles_reports",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("tickle_id", sa.String(length=64), nullable=False),
        sa.Column("target", sa.String(length=16), nullable=False),
        sa.Column("target_id", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=False),
        sa.Column("reports", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("target", "target_id"),
    )
    op.create_index(op.f("ix_tickles_reports_tickle_id"), "tickles_reports", ["tickle_id"], unique=False)
    with op.batch_alter_table("settleit_disputes") as b:
        b.add_column(sa.Column("reports", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("publish_blocked", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("settleit_disputes") as b:
        b.drop_column("publish_blocked")
        b.drop_column("reports")
    op.drop_index(op.f("ix_tickles_reports_tickle_id"), table_name="tickles_reports")
    op.drop_table("tickles_reports")
