"""support: daily counts of the web app's error page, by route pattern and error digest. Expand-only: one new table.

Revision ID: d8b3f1a6c704
Revises: c4e8a2d7f9b1
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d8b3f1a6c704"
down_revision = "c4e8a2d7f9b1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "support_crash_counts",
        sa.Column("day", sa.String(length=10), nullable=False),
        sa.Column("route", sa.String(length=300), nullable=False),
        sa.Column("digest", sa.String(length=40), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("day", "route", "digest", name="uq_support_crash_counts_day_route_digest"),
    )


def downgrade() -> None:
    op.drop_table("support_crash_counts")
