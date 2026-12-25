"""coopmodel: frozen decisions, invitations, checked data entries, evidence for rounds, notice, deletion requests.

Existing rows keep their meaning: listed data counts as checked, rulebooks are version 1. Rounds left "running" become
"planned" and lose the made-up job reference of the old stand-in (nothing ever ran); a file listed twice stays listed
once; versions made before have no evidence record.

Revision ID: c0a7d3e9f152
Revises: b8c1e5f7a2d4
"""
from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op

from agora.core.db import JSONType

revision = "c0a7d3e9f152"
down_revision = "b8c1e5f7a2d4"
branch_labels = None
depends_on = None

LIVE = sa.text("status IN ('pending', 'active')")


def _base() -> list[sa.Column]:
    return [sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False)]


def _s(name: str, size: int = 64, default: str | None = None, null: bool = False) -> sa.Column:
    return sa.Column(name, sa.String(size), nullable=null, server_default=default)


def _json(name: str, default: str | None = None) -> sa.Column:
    return sa.Column(name, JSONType(), nullable=False, server_default=default)


def _time(name: str, null: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=null)


def _index(table: str, *cols: str) -> None:
    for c in cols:
        op.create_index(f"ix_{table}_{c}", table, [c])


def _clean_up(conn: sa.Connection) -> None:
    conn.execute(sa.text("UPDATE coopmodel_contributions SET status = 'withdrawn' WHERE status = 'active' AND EXISTS ("
                         "SELECT 1 FROM coopmodel_contributions o WHERE o.coop_id = coopmodel_contributions.coop_id "
                         "AND o.sha256 = coopmodel_contributions.sha256 AND o.status = 'active' "
                         "AND (o.created_at < coopmodel_contributions.created_at OR "
                         "(o.created_at = coopmodel_contributions.created_at AND o.id < coopmodel_contributions.id)))"))
    seen: dict[str, set[int]] = {}
    rows = conn.execute(sa.text("SELECT id, coop_id, number, status, location FROM coopmodel_rounds "
                                "ORDER BY coop_id, CASE WHEN status = 'done' THEN 0 ELSE 1 END, number, created_at, id")).all()
    top: dict[str, int] = {}
    for r in rows:
        top[r.coop_id] = max(top.get(r.coop_id, 0), r.number)
    for r in rows:
        used = seen.setdefault(r.coop_id, set())
        n = r.number
        if n in used:
            n = top[r.coop_id] = top[r.coop_id] + 1
        used.add(n)
        loc = json.loads(r.location) if isinstance(r.location, str) else dict(r.location or {})
        conn.execute(sa.text("UPDATE coopmodel_rounds SET number = :n, location = :loc, status = :s WHERE id = :id").bindparams(
            sa.bindparam("loc", type_=JSONType())),
            {"n": n, "loc": {**loc, "simulated": True}, "s": "planned" if r.status == "running" else r.status, "id": r.id})
    conn.execute(sa.text("UPDATE coopmodel_rounds SET job_ref = NULL WHERE job_ref LIKE 'fake-job-%'"))


def upgrade() -> None:
    _clean_up(op.get_bind())
    op.add_column("coopmodel_coops", sa.Column("rulebook_version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("coopmodel_coops", _time("closed_at"))
    op.add_column("coopmodel_members", sa.Column("agreed_version", sa.Integer(), nullable=True))
    op.add_column("coopmodel_members", _time("leaving_at"))
    op.add_column("coopmodel_contributions", _s("checked_by_group", null=True))
    op.add_column("coopmodel_contributions", _s("note", 500, ""))
    op.create_index("uq_coopmodel_live_file", "coopmodel_contributions", ["coop_id", "sha256"], unique=True,
                    postgresql_where=LIVE, sqlite_where=LIVE)
    for col in (_s("opened_by_group", 64, ""), _json("changes", "[]"), _s("reported_sha256", null=True),
                _s("reported_by", null=True), _s("reported_group_id", null=True), _s("note", 2000, "")):
        op.add_column("coopmodel_rounds", col)
    with op.batch_alter_table("coopmodel_rounds") as t:
        t.create_unique_constraint("uq_coopmodel_round_number", ["coop_id", "number"])
    op.add_column("coopmodel_versions", _json("evidence", "{}"))
    op.add_column("coopmodel_versions", _json("terms", "{}"))
    op.add_column("coopmodel_licenses", sa.Column("ended", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.create_table("coopmodel_invites", *_base(), _s("coop_id"), _s("user_id"), _s("invited_by"), _s("status", 16),
                    _time("expires_at", False), sa.UniqueConstraint("coop_id", "user_id"))
    _index("coopmodel_invites", "coop_id", "user_id", "invited_by")
    op.create_table("coopmodel_decisions", *_base(), _s("coop_id"), _s("proposal_id"), _s("action", 32), _s("subject_id"),
                    _s("title", 300), _json("payload"), _s("proposer_id"), _s("group_id"), _json("voters"), _json("units"),
                    _json("contribution_ids"), _s("closes_at", 40), _s("status", 16), _s("outcome", 500), _json("result"),
                    sa.UniqueConstraint("proposal_id"))
    _index("coopmodel_decisions", "coop_id", "proposer_id", "status")
    op.create_table("coopmodel_purges", *_base(), _s("coop_id"), _s("group_id"), _json("items"), _json("waiting"),
                    _json("confirmed"))
    _index("coopmodel_purges", "coop_id", "group_id")


def downgrade() -> None:
    for table in ("coopmodel_purges", "coopmodel_decisions", "coopmodel_invites"):
        op.drop_table(table)
    op.drop_column("coopmodel_licenses", "ended")
    op.drop_column("coopmodel_versions", "terms")
    op.drop_column("coopmodel_versions", "evidence")
    with op.batch_alter_table("coopmodel_rounds") as t:
        t.drop_constraint("uq_coopmodel_round_number", type_="unique")
    op.execute("UPDATE coopmodel_rounds SET status = 'running' WHERE status IN ('planned', 'reported')")
    for col in ("note", "reported_group_id", "reported_by", "reported_sha256", "changes", "opened_by_group"):
        op.drop_column("coopmodel_rounds", col)
    op.drop_index("uq_coopmodel_live_file", table_name="coopmodel_contributions")
    # The older code knows no unchecked entries: they must not start to count.
    op.execute("UPDATE coopmodel_contributions SET status = 'withdrawn' WHERE status IN ('pending', 'rejected')")
    op.drop_column("coopmodel_contributions", "note")
    op.drop_column("coopmodel_contributions", "checked_by_group")
    op.drop_column("coopmodel_members", "leaving_at")
    op.drop_column("coopmodel_members", "agreed_version")
    op.drop_column("coopmodel_coops", "closed_at")
    op.drop_column("coopmodel_coops", "rulebook_version")
