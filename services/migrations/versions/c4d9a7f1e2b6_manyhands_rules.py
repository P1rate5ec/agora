"""manyhands: minimum labs, ethics confirmation, signed terms text, failed follow-ups; widen authorship_rule
(one of the four rules is 36 characters and did not fit in 32 on Postgres).

Revision ID: c4d9a7f1e2b6
Revises: c3a9f0d17b62
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agora.core.db import JSONType

revision = "c4d9a7f1e2b6"
down_revision = "c3a9f0d17b62"
branch_labels = None
depends_on = None

_STUDIES = "manyhands_studies"
_LABS = "manyhands_labs"


def _columns() -> list[tuple[str, sa.Column]]:
    when = sa.DateTime(timezone=True)
    return [
        (_STUDIES, sa.Column("min_labs", sa.Integer(), nullable=False, server_default="2")),
        (_STUDIES, sa.Column("ethics_required", sa.Boolean(), nullable=False, server_default=sa.false())),
        (_STUDIES, sa.Column("frozen_terms", sa.Text(), nullable=True)),
        (_STUDIES, sa.Column("problems", JSONType(), nullable=True)),
        (_STUDIES, sa.Column("cancelled_reason", sa.String(500), nullable=False, server_default="")),
        (_STUDIES, sa.Column("short_notified_at", when, nullable=True)),
        (_LABS, sa.Column("ethics_status", sa.String(16), nullable=False, server_default="pending")),
        (_LABS, sa.Column("ethics_ref", sa.String(200), nullable=False, server_default="")),
        (_LABS, sa.Column("reminded_at", when, nullable=True)),
    ]


def upgrade() -> None:
    for table, column in _columns():
        op.add_column(table, column)
    if op.get_bind().dialect.name != "sqlite":  # SQLite does not enforce the length
        op.alter_column(_STUDIES, "authorship_rule", type_=sa.String(64), existing_type=sa.String(32),
                        existing_nullable=False)


def downgrade() -> None:
    # authorship_rule stays wide: shrinking it would break stored rules, and older code reads it the same.
    for table, column in reversed(_columns()):
        op.drop_column(table, column.name)
