"""rulebooks: one active and one proposed rulebook per group, one objection per member and title, withdrawn
objections, rulebook titles and research-office acknowledgements. Existing duplicate rows are tidied first.

Revision ID: a1f7c3d9e5b2
Revises: c4d9a7f1e2b6
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a1f7c3d9e5b2"
down_revision = "c4d9a7f1e2b6"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)


def _later(table: str, same: str) -> str:
    """SQL: a newer row (version, then time, then id) exists in `table` for the same `same` columns."""
    return (f"EXISTS (SELECT 1 FROM {table} n WHERE {same} AND (n.version > r.version "
            f"OR (n.version = r.version AND (n.created_at > r.created_at "
            f"OR (n.created_at = r.created_at AND n.id > r.id)))))")


def _tidy() -> None:
    conn = op.get_bind()
    for status, instead in (("active", "superseded"), ("proposed", "outdated")):
        later = _later("rulebooks_rulebooks", f"n.group_id = r.group_id AND n.status = '{status}'")
        conn.execute(sa.text(f"UPDATE rulebooks_rulebooks AS r SET status = '{instead}' "
                             f"WHERE r.status = '{status}' AND {later}"))
    # two proposals made at the same moment could share a version number: renumber that group's history in order
    groups = conn.execute(sa.text("SELECT group_id FROM rulebooks_rulebooks GROUP BY group_id, version "
                                  "HAVING COUNT(*) > 1")).scalars().all()
    for gid in set(groups):
        ids = conn.execute(sa.text("SELECT id FROM rulebooks_rulebooks WHERE group_id = :g "
                                   "ORDER BY version, created_at, id"), {"g": gid}).scalars().all()
        for n, rid in enumerate(ids, 1):
            conn.execute(sa.text("UPDATE rulebooks_rulebooks SET version = :v WHERE id = :i"), {"v": n, "i": rid})
    # the first objection of each person stays
    conn.execute(sa.text("DELETE FROM rulebooks_objections AS r WHERE EXISTS (SELECT 1 FROM rulebooks_objections n "
                         "WHERE n.title_id = r.title_id AND n.user_id = r.user_id AND (n.created_at < r.created_at "
                         "OR (n.created_at = r.created_at AND n.id < r.id)))"))


def _stamped(name: str, *columns: sa.Column) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.String(length=64), primary_key=True),
        *columns,
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        *([sa.UniqueConstraint("title_id", name="uq_rulebooks_title")] if name == "rulebooks_titles" else []),
    )


def upgrade() -> None:
    _tidy()
    with op.batch_alter_table("rulebooks_rulebooks") as batch:
        batch.create_unique_constraint("uq_rulebooks_group_version", ["group_id", "version"])
    for status in ("active", "proposed"):
        where = sa.text(f"status = '{status}'")
        op.create_index(f"uq_rulebooks_one_{status}", "rulebooks_rulebooks", ["group_id"], unique=True,
                        postgresql_where=where, sqlite_where=where)
    with op.batch_alter_table("rulebooks_objections") as batch:
        batch.add_column(sa.Column("withdrawn_at", TZ, nullable=True))
        batch.create_unique_constraint("uq_rulebooks_objection", ["title_id", "user_id"])
    _stamped("rulebooks_titles", sa.Column("title_id", sa.String(length=64), nullable=False),
             sa.Column("group_id", sa.String(length=64), nullable=False),
             sa.Column("rulebook_id", sa.String(length=64), nullable=False))
    op.create_index("ix_rulebooks_titles_group_id", "rulebooks_titles", ["group_id"])
    _stamped("rulebooks_acknowledgements", sa.Column("group_id", sa.String(length=64), nullable=False),
             sa.Column("rulebook_id", sa.String(length=64), nullable=False),
             sa.Column("office", sa.String(length=200), nullable=False),
             sa.Column("statement", sa.Text(), nullable=False),
             sa.Column("acknowledged_on", sa.Date(), nullable=False),
             sa.Column("added_by", sa.String(length=64), nullable=False))
    for col in ("group_id", "rulebook_id"):
        op.create_index(f"ix_rulebooks_acknowledgements_{col}", "rulebooks_acknowledgements", [col])


def downgrade() -> None:
    op.drop_table("rulebooks_acknowledgements")
    op.drop_table("rulebooks_titles")
    with op.batch_alter_table("rulebooks_objections") as batch:
        batch.drop_constraint("uq_rulebooks_objection", type_="unique")
        batch.drop_column("withdrawn_at")
    for status in ("active", "proposed"):
        op.drop_index(f"uq_rulebooks_one_{status}", table_name="rulebooks_rulebooks")
    with op.batch_alter_table("rulebooks_rulebooks") as batch:
        batch.drop_constraint("uq_rulebooks_group_version", type_="unique")
