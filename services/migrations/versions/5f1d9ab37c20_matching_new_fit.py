"""matching: the notice about new people who fit (matching_new_fit) and when a member's profile was first complete
enough to match on (matching_fingerprints.ready_at). Expand-only: one new table, one nullable column with its index.

Members who are already described well enough to be matched get `ready_at` = the day their fingerprint was made, so
nobody who has been here for months is ever announced as new.

Revision ID: 5f1d9ab37c20
Revises: d7a3f9c1e5b2
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "5f1d9ab37c20"
down_revision = "d7a3f9c1e5b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "matching_new_fit",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("wanted", sa.Boolean(), nullable=False),
        sa.Column("since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("looked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_matching_new_fit_user_id", "matching_new_fit", ["user_id"], unique=True)
    op.create_index("ix_matching_new_fit_looked_at", "matching_new_fit", ["looked_at"])
    op.add_column("matching_fingerprints", sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_matching_fingerprints_ready_at", "matching_fingerprints", ["ready_at"])

    fp = sa.table("matching_fingerprints", sa.column("id", sa.String), sa.column("vector"),
                  sa.column("fields", agora.core.db.JSONType()), sa.column("topics", agora.core.db.JSONType()),
                  sa.column("n_works", sa.Integer), sa.column("created_at", sa.DateTime(timezone=True)),
                  sa.column("ready_at", sa.DateTime(timezone=True)))
    conn = op.get_bind()
    rows = conn.execute(sa.select(fp.c.id, fp.c.fields, fp.c.topics, fp.c.n_works).where(fp.c.vector.is_not(None))).all()
    ready = [r.id for r in rows if r.fields or r.topics or r.n_works]
    for i in range(0, len(ready), 500):
        conn.execute(sa.update(fp).where(fp.c.id.in_(ready[i:i + 500])).values(ready_at=fp.c.created_at))


def downgrade() -> None:
    op.drop_index("ix_matching_fingerprints_ready_at", table_name="matching_fingerprints")
    op.drop_column("matching_fingerprints", "ready_at")
    op.drop_table("matching_new_fit")
