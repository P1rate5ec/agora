"""lookthenpay + ideamarket: agreed terms, held package, time limits, versions. Expand-only, safe with existing rows.

Revision ID: c3d7a9e1f5b8
Revises: b8c1e5f7a2d4
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c3d7a9e1f5b8"
down_revision = "b8c1e5f7a2d4"
branch_labels = None
depends_on = None

JSONB = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
WHEN = sa.DateTime(timezone=True)

ONE = {"nullable": False, "server_default": "1"}
ADDED: dict[str, list[tuple]] = {
    "lookthenpay_listings": [("search_text", sa.Text(), {"nullable": False, "server_default": ""}),
                             ("revision", sa.Integer(), ONE)],
    "lookthenpay_purchases": [("terms", JSONB, {}), ("arbiter_id", sa.String(64), {}),
                              ("package_sha256", sa.String(64), {}), ("package_size", sa.BigInteger(), {}),
                              ("history", JSONB, {}), ("funded_at", WHEN, {}), ("expires_at", WHEN, {}),
                              ("wiped_at", WHEN, {})],
    "ideamarket_ideas": [("version", sa.Integer(), ONE)],
    "ideamarket_scores": [("version", sa.Integer(), ONE)],
    "ideamarket_matches": [("terms_by", sa.String(64), {}), ("agreement", sa.Text(), {}),
                           ("idea_version", sa.Integer(), ONE), ("expires_at", WHEN, {})],
}
INDEXED = ("lookthenpay_purchases", "ideamarket_matches")


def upgrade() -> None:
    for table, columns in ADDED.items():
        for name, kind, extra in columns:
            op.add_column(table, sa.Column(name, kind, **{"nullable": True, **extra}))
    for table in INDEXED:
        op.create_index(f"ix_{table}_expires_at", table, ["expires_at"])
    op.execute("UPDATE lookthenpay_listings SET search_text = lower(title)")


def downgrade() -> None:
    for table in INDEXED:
        op.drop_index(f"ix_{table}_expires_at", table_name=table)
    for table, columns in reversed(ADDED.items()):
        for name, _kind, _extra in reversed(columns):
            op.drop_column(table, name)
