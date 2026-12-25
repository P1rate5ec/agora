"""business: plan terms, invite links, muted organisations, hand follow-ups

Revision ID: d4a7c1e9b2f6
Revises: c3d7a9e1f5b8
"""
import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "d4a7c1e9b2f6"
down_revision = "c3d7a9e1f5b8"
branch_labels = None
depends_on = None

_STRINGS = (("business_orgs", "plan_cycle", 16), ("business_seats", "code_hash", 64),
            ("business_interests", "answered_by", 64), ("business_intros", "hand_id", 64))


def upgrade() -> None:
    op.add_column("business_orgs", sa.Column("plan_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("business_optins", sa.Column("muted_orgs", agora.core.db.JSONType(), nullable=True))
    for table, column, size in _STRINGS:
        op.add_column(table, sa.Column(column, sa.String(size), nullable=False, server_default=""))
    op.create_index("ix_business_seats_code_hash", "business_seats", ["code_hash"])


def downgrade() -> None:
    op.drop_index("ix_business_seats_code_hash", table_name="business_seats")
    for table, column, _ in reversed(_STRINGS):
        op.drop_column(table, column)
    op.drop_column("business_optins", "muted_orgs")
    op.drop_column("business_orgs", "plan_until")
