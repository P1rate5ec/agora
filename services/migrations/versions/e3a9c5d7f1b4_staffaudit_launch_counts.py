"""staffaudit: anonymous figures of the staff "Launch" page (no member ids). Expand-only: one new table.

Revision ID: e3a9c5d7f1b4
Revises: d7a3f9c1e5b2
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e3a9c5d7f1b4"
down_revision = "d7a3f9c1e5b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "staffaudit_launch_counts",
        sa.Column("scope", sa.String(length=8), nullable=False),
        sa.Column("bucket", sa.String(length=10), nullable=False),
        sa.Column("metric", sa.String(length=24), nullable=False),
        sa.Column("low", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scope", "bucket", "metric", name="uq_staffaudit_launch_counts"),
    )


def downgrade() -> None:
    op.drop_table("staffaudit_launch_counts")
