"""missing piece and pilot match: one answer per person (unique indexes), closing outcome, follow-up times

Duplicates that a race left behind are removed first: the row that says most is kept (an answered one before a waiting
one, then the oldest).

Revision ID: c1a7e9d3b5f8
Revises: b8c1e5f7a2d4
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c1a7e9d3b5f8"
down_revision = "b8c1e5f7a2d4"
branch_labels = None
depends_on = None

UNIQUE = [  # (index, table, columns, order that puts the row to keep first)
    ("uq_missingpiece_pings_request_user", "missingpiece_pings", ("request_id", "user_id"),
     "CASE status WHEN 'helping' THEN 0 WHEN 'declined' THEN 1 ELSE 2 END, created_at, id"),
    ("uq_missingpiece_team_invites_group_user", "missingpiece_team_invites", ("group_id", "user_id"),
     "CASE status WHEN 'accepted' THEN 0 WHEN 'declined' THEN 1 ELSE 2 END, created_at, id"),
    ("uq_missingpiece_replication_results_challenge_user", "missingpiece_replication_results", ("challenge_id", "user_id"),
     "created_at, id"),
]


def upgrade() -> None:
    op.add_column("missingpiece_requests", sa.Column("outcome", sa.String(length=16), nullable=True))
    op.add_column("missingpiece_requests", sa.Column("nudged_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("missingpiece_pings", sa.Column("source", sa.String(length=16), nullable=False, server_default="match"))
    op.execute("UPDATE missingpiece_pings SET source = 'referral' WHERE referred_by IS NOT NULL")
    op.add_column("missingpiece_replication_results",
                  sa.Column("independent", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("pilotmatch_invites", sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True))
    for name, table, cols, keep in UNIQUE:
        op.execute(f"DELETE FROM {table} WHERE id IN (SELECT id FROM (SELECT id, ROW_NUMBER() OVER ("  # noqa: S608 - constants above
                   f"PARTITION BY {', '.join(cols)} ORDER BY {keep}) AS n FROM {table}) d WHERE n > 1)")
        op.create_index(name, table, list(cols), unique=True)


def downgrade() -> None:
    for name, table, _cols, _keep in reversed(UNIQUE):
        op.drop_index(name, table_name=table)
    with op.batch_alter_table("pilotmatch_invites") as b:
        b.drop_column("reminded_at")
    with op.batch_alter_table("missingpiece_replication_results") as b:
        b.drop_column("independent")
    with op.batch_alter_table("missingpiece_pings") as b:
        b.drop_column("source")
    with op.batch_alter_table("missingpiece_requests") as b:
        b.drop_column("nudged_at")
        b.drop_column("outcome")
