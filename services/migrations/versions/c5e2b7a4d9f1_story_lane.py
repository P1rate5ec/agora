"""rosetta, making of, folklore: consent, run state, approval versions, one review and report per member.

Existing rows survive (new columns are nullable or have server defaults). Duplicate reviews, reports and feedback,
which only a race could have created, are removed before the unique constraints are added (the newest vote stays).

Revision ID: c5e2b7a4d9f1
Revises: c7a1d4e9f3b6
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agora.core.db import JSONType

revision = "c5e2b7a4d9f1"
down_revision = "c7a1d4e9f3b6"
branch_labels = None
depends_on = None

_UNIQUE = (
    ("folklore_reviews", "uq_folklore_review", ["statement_id", "reviewer_id"], "voted_at"),
    ("folklore_reports", "uq_folklore_report", ["statement_id", "reporter_id"], "created_at"),
    ("rosetta_feedback", "uq_rosetta_feedback_item", ["user_id", "report_id", "item_key"], "updated_at"),
)


def upgrade() -> None:
    op.create_table(
        "rosetta_consents",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_rosetta_consents_user_id", "rosetta_consents", ["user_id"], unique=True)
    op.add_column("rosetta_reports", sa.Column("state", sa.String(length=16), nullable=False, server_default="ok"))
    op.add_column("rosetta_reports", sa.Column("generating_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("rosetta_reports", sa.Column("sent_queries", JSONType(), nullable=True))
    op.add_column("makingof_stories", sa.Column("published_by", sa.String(length=64), nullable=False, server_default=""))
    op.add_column("makingof_stories", sa.Column("title", sa.String(length=300), nullable=False, server_default=""))
    op.add_column("makingof_stories", sa.Column("declined", JSONType(), nullable=True))
    op.add_column("makingof_stories", sa.Column("meta", JSONType(), nullable=True))
    op.add_column("folklore_statements", sa.Column("prior_status", sa.String(length=16), nullable=False,
                                                   server_default=""))
    op.add_column("folklore_reports", sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True))
    for table, name, cols, newest in _UNIQUE:
        same = ", ".join(cols)
        op.execute(sa.text(
            f"DELETE FROM {table} WHERE id IN (SELECT id FROM (SELECT id, row_number() OVER (PARTITION BY {same} "
            f"ORDER BY CASE WHEN {newest} IS NULL THEN 1 ELSE 0 END, {newest} DESC, id) AS n FROM {table}) t "
            f"WHERE n > 1)"))
        with op.batch_alter_table(table) as batch:
            batch.create_unique_constraint(name, cols)


def downgrade() -> None:
    for table, name, _, _ in reversed(_UNIQUE):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(name, type_="unique")
    op.drop_column("folklore_reports", "resolved_at")
    op.drop_column("folklore_statements", "prior_status")
    for col in ("meta", "declined", "title", "published_by"):
        op.drop_column("makingof_stories", col)
    for col in ("sent_queries", "generating_at", "state"):
        op.drop_column("rosetta_reports", col)
    op.drop_index("ix_rosetta_consents_user_id", table_name="rosetta_consents")
    op.drop_table("rosetta_consents")
