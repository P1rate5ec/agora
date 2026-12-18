"""Merge the matching-answers line (main) with the age-holds line (adults-only branch).

Revision ID: 419bb7264595
Revises: b5d9f3a7c1e4, e6a2c9d4f8b1
Create Date: 2026-12-18
"""

revision = "419bb7264595"
down_revision = ("b5d9f3a7c1e4", "e6a2c9d4f8b1")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass  # no schema change: joins the two heads so `alembic upgrade head` has one target


def downgrade() -> None:
    pass
