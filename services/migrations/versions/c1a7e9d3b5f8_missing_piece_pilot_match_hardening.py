"""missing piece and pilot match: one answer per person (unique indexes), closing outcome, follow-up times

Duplicates that a race left behind are removed first: the row that says most is kept (an answered one before a waiting
one, then the oldest). Notices to tool makers lose the id of the lab member who caused them.

Revision ID: c1a7e9d3b5f8
Revises: b8c1e5f7a2d4
"""
from __future__ import annotations

import json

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


ASKS = "missingpiece_opportunity_asks"
MAKER_NOTICES = "'pilotmatch.accepted', 'pilotmatch.checkin', 'pilotmatch.feedback'"


def _forget_lab_members() -> None:
    """The maker is never told who in a lab acted; older notices carried that id."""
    bind = op.get_bind()
    for table, column, where in (("notifications_items", "data", f"kind IN ({MAKER_NOTICES})"),
                                 ("notifications_outbox", "message", "CAST(message AS TEXT) LIKE '%pilotmatch.%'")):
        for row_id, raw in bind.execute(sa.text(f"SELECT id, CAST({column} AS TEXT) FROM {table} WHERE {where}")).all():  # noqa: S608 - constants above
            old = json.loads(raw or "{}")
            if not isinstance(old, dict) or (table == "notifications_outbox" and str(old.get("kind")) not in MAKER_NOTICES):
                continue
            new = {k: v for k, v in old.items() if k != "actor_id"}
            if isinstance(new.get("data"), dict):
                new["data"] = {k: v for k, v in new["data"].items() if k != "actor_id"}
            if new != old:
                cast = "CAST(:v AS JSONB)" if bind.dialect.name == "postgresql" else ":v"
                bind.execute(sa.text(f"UPDATE {table} SET {column} = {cast} WHERE id = :i"), {"v": json.dumps(new), "i": row_id})  # noqa: S608
    op.execute(f"UPDATE notifications_email_notices SET actor_id = NULL WHERE kind IN ({MAKER_NOTICES})")  # noqa: S608


def upgrade() -> None:
    _forget_lab_members()
    op.create_table(
        ASKS,
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("opportunity_id", sa.String(length=64), nullable=False),
        sa.Column("asker_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("why", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("interested_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("opportunity_id", "asker_id", "user_id", "created_at"):
        op.create_index(f"ix_{ASKS}_{column}", ASKS, [column])
    op.create_index("uq_missingpiece_opportunity_asks", ASKS, ["opportunity_id", "asker_id", "user_id"], unique=True)
    op.add_column("missingpiece_requests", sa.Column("outcome", sa.String(length=16), nullable=True))
    op.add_column("missingpiece_requests", sa.Column("nudged_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("missingpiece_pings", sa.Column("source", sa.String(length=16), nullable=False, server_default="match"))
    op.add_column("missingpiece_pings", sa.Column("group_invited_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE missingpiece_pings SET source = 'referral' WHERE referred_by IS NOT NULL")
    op.add_column("missingpiece_replication_results",
                  sa.Column("independent", sa.Boolean(), nullable=False, server_default=sa.false()))  # never checked: not independent
    op.add_column("pilotmatch_invites", sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True))
    for name, table, cols, keep in UNIQUE:
        op.execute(f"DELETE FROM {table} WHERE id IN (SELECT id FROM (SELECT id, ROW_NUMBER() OVER ("  # noqa: S608 - constants above
                   f"PARTITION BY {', '.join(cols)} ORDER BY {keep}) AS n FROM {table}) d WHERE n > 1)")
        op.create_index(name, table, list(cols), unique=True)


def downgrade() -> None:
    op.drop_table(ASKS)
    for name, table, _cols, _keep in reversed(UNIQUE):
        op.drop_index(name, table_name=table)
    with op.batch_alter_table("pilotmatch_invites") as b:
        b.drop_column("reminded_at")
    with op.batch_alter_table("missingpiece_replication_results") as b:
        b.drop_column("independent")
    with op.batch_alter_table("missingpiece_pings") as b:
        b.drop_column("group_invited_at")
        b.drop_column("source")
    with op.batch_alter_table("missingpiece_requests") as b:
        b.drop_column("nudged_at")
        b.drop_column("outcome")
