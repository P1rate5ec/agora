"""raceradar: keyed tags, sealed labels, alert reasons and dismissal, per-category cursors. nearmiss: circle
invitations that need acceptance, sharing settings, batched release of tests. Safe on existing rows: old fingerprints
are converted to keyed tags by the module itself (raceradar/keyed.py, scheme 1 -> 2), groups that an old circle listed
become invitations their admins can accept, and old reports are released by the job like new ones.

Revision ID: c6a1d9e4f2b7
Revises: c5a9e2d7f104
"""
from __future__ import annotations

import json
import re
import secrets
import uuid

import sqlalchemy as sa
from alembic import op

revision = "c6a1d9e4f2b7"
down_revision = "c5a9e2d7f104"
branch_labels = None
depends_on = None

_JSON = sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql")


def _ts(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _str(name: str, size: int = 64, default: str | None = None) -> sa.Column:
    return sa.Column(name, sa.String(length=size), nullable=False, server_default=default)


def _base() -> list[sa.Column]:
    return [sa.Column("id", sa.String(length=64), primary_key=True), _ts("created_at"), _ts("updated_at")]


def _drop_duplicates(table: str, columns: str, keep: str) -> None:
    """Keep one row of each set: the first in the order `keep`."""
    op.execute(sa.text(f"DELETE FROM {table} WHERE id IN (SELECT id FROM (SELECT id, ROW_NUMBER() OVER ("  # noqa: S608 - constants
                       f"PARTITION BY {columns} ORDER BY {keep}) AS n FROM {table}) d WHERE n > 1)"))


def upgrade() -> None:
    with op.batch_alter_table("raceradar_fingerprints") as t:
        t.alter_column("label", existing_type=sa.String(length=80), type_=sa.Text(), existing_nullable=False)
        t.add_column(sa.Column("phrase_hashes", _JSON, nullable=True))
        t.add_column(sa.Column("scheme", sa.Integer(), nullable=False, server_default="1"))
        t.add_column(_str("key_name", 32, default="tags"))
    _drop_duplicates("raceradar_alerts", "group_id, paper_key", "created_at, id")
    with op.batch_alter_table("raceradar_alerts") as t:
        t.add_column(sa.Column("why", sa.Text(), nullable=False, server_default=""))
        t.add_column(_ts("dismissed_at", nullable=True))
        t.add_column(_str("dismissed_by", default=""))
        t.create_unique_constraint("uq_raceradar_alerts_group_paper", ["group_id", "paper_key"])
    # what the two groups already agreed or answered is kept before a copy nobody touched
    _drop_duplicates("raceradar_overlaps", "fingerprint_a, fingerprint_b",
                     "CASE WHEN status = 'revealed' THEN 0 WHEN consent_a IS NOT NULL AND consent_b IS NOT NULL THEN 1 "
                     "WHEN consent_a IS NOT NULL OR consent_b IS NOT NULL THEN 2 WHEN status = 'pending' THEN 3 ELSE 4 END, "
                     "detected_at, id")
    with op.batch_alter_table("raceradar_overlaps") as t:
        t.add_column(_str("consent_a_by", default=""))
        t.add_column(_str("consent_b_by", default=""))
        t.create_unique_constraint("uq_raceradar_overlaps_pair", ["fingerprint_a", "fingerprint_b"])
    op.create_table("raceradar_cursors", sa.Column("id", sa.String(length=64), primary_key=True),
                    _str("category", 40), _ts("fetched_at", nullable=True), sa.Column("failed", sa.Boolean(), nullable=False),
                    sa.Column("cut_short", sa.Boolean(), nullable=False, server_default=sa.false()),
                    sa.UniqueConstraint("category"))
    op.create_table("raceradar_keys", *_base(), _str("name", 32), sa.Column("sealed", sa.Text(), nullable=False),
                    sa.UniqueConstraint("name"))

    with op.batch_alter_table("nearmiss_circles") as t:
        t.add_column(_str("join_code", 32, default=""))
    op.create_index("ix_nearmiss_circles_join_code", "nearmiss_circles", ["join_code"])
    with op.batch_alter_table("nearmiss_reports") as t:
        t.add_column(_ts("released_at", nullable=True))
    op.create_table("nearmiss_circle_groups", *_base(), _str("circle_id"), _str("group_id"), _str("status", 16),
                    _str("invited_by"), _str("answered_by"),
                    sa.UniqueConstraint("circle_id", "group_id", name="uq_nearmiss_circle_groups_pair"))
    op.create_index("ix_nearmiss_circle_groups_circle_id", "nearmiss_circle_groups", ["circle_id"])
    op.create_index("ix_nearmiss_circle_groups_group_id", "nearmiss_circle_groups", ["group_id"])
    op.create_table("nearmiss_settings", *_base(), _str("group_id"),
                    sa.Column("members_may_share", sa.Boolean(), nullable=False), sa.UniqueConstraint("group_id"))
    _seat_old_circles()
    _replace_regexes()


def _replace_regexes() -> None:
    """Tests held regular expressions, which can hang whoever runs them; they are now patterns with * ? # (patterns.py).
    One that is plain text carries over. A report left without any rule is withdrawn (its team still sees it)."""
    bind = op.get_bind()
    table = sa.table("nearmiss_reports", sa.column("id"), sa.column("test", _JSON), sa.column("status"))
    for rid, test in bind.execute(sa.select(table.c.id, table.c.test)).fetchall():
        prop = dict((test or {}).get("property") or {})
        old = prop.pop("regex_absent", None)
        if old is None:
            continue
        plain = [p for p in old if len(p) >= 3 and re.fullmatch(r"[\w\s:;,=/@%&'\"<>~-]+", p)]
        prop["pattern_absent"] = plain
        values: dict = {"test": {**test, "property": prop}}
        if not (plain or prop.get("must_contain") or prop.get("must_not_contain")):
            values["status"] = "withdrawn"
        bind.execute(sa.update(table).where(table.c.id == rid).values(**values))


def _seat_old_circles() -> None:
    bind = op.get_bind()
    circles = bind.execute(sa.text("SELECT id, owner_group_id, created_by, group_ids, created_at FROM nearmiss_circles"))
    add = sa.text("INSERT INTO nearmiss_circle_groups (id, circle_id, group_id, status, invited_by, answered_by, "
                  "created_at, updated_at) VALUES (:id, :circle, :grp, :status, :by, :answered, :at, :at)")
    for cid, owner, creator, listed, at in circles.fetchall():
        bind.execute(sa.text("UPDATE nearmiss_circles SET join_code = :c WHERE id = :i"),
                     {"c": secrets.token_hex(12), "i": cid})
        ids = json.loads(listed) if isinstance(listed, str) else (listed or [])
        for gid in dict.fromkeys([owner, *ids]):
            mine = gid == owner
            bind.execute(add, {"id": uuid.uuid4().hex, "circle": cid, "grp": gid,
                               "status": "accepted" if mine else "invited", "by": creator,
                               "answered": creator if mine else "", "at": at})


def downgrade() -> None:
    op.drop_table("nearmiss_settings")
    op.drop_table("nearmiss_circle_groups")
    with op.batch_alter_table("nearmiss_reports") as t:
        t.drop_column("released_at")
    op.drop_index("ix_nearmiss_circles_join_code", "nearmiss_circles")
    with op.batch_alter_table("nearmiss_circles") as t:
        t.drop_column("join_code")
    op.drop_table("raceradar_keys")
    op.drop_table("raceradar_cursors")
    with op.batch_alter_table("raceradar_overlaps") as t:
        t.drop_constraint("uq_raceradar_overlaps_pair", type_="unique")
        t.drop_column("consent_b_by")
        t.drop_column("consent_a_by")
    with op.batch_alter_table("raceradar_alerts") as t:
        t.drop_constraint("uq_raceradar_alerts_group_paper", type_="unique")
        t.drop_column("dismissed_by")
        t.drop_column("dismissed_at")
        t.drop_column("why")
    # Keyed tags and sealed labels cannot be turned back: forget the drafts rather than keep unreadable ones.
    op.execute(sa.text("DELETE FROM raceradar_alerts"))
    op.execute(sa.text("DELETE FROM raceradar_fingerprints WHERE scheme = 2"))
    with op.batch_alter_table("raceradar_fingerprints") as t:
        t.drop_column("key_name")
        t.drop_column("scheme")
        t.drop_column("phrase_hashes")
        t.alter_column("label", existing_type=sa.Text(), type_=sa.String(length=80), existing_nullable=False)
