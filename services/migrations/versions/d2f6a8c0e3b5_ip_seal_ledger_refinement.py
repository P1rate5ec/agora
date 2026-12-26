"""seal, ledger, ipregistry, cleantitle: blinded seals, people on rules and items, versions, changes, signed text.
Additive: new columns are nullable or have a server default; existing rows are indexed in ipregistry_people.

Revision ID: d2f6a8c0e3b5
Revises: a7d2f4c6e8b1
"""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d2f6a8c0e3b5"
down_revision = "a7d2f4c6e8b1"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _col(name: str, length: int = 64, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.String(length=length), nullable=nullable)


def _table(name: str, columns: list[sa.Column], unique: list[str], indexes: list[str], times: bool = True) -> None:
    stamps = [sa.Column(c, sa.DateTime(timezone=True), nullable=False) for c in ("created_at", "updated_at")] if times else []
    op.create_table(name, sa.Column("id", sa.String(length=64), primary_key=True), *columns, *stamps,
                    *([sa.UniqueConstraint(*unique)] if unique else []))
    for c in indexes:
        op.create_index(f"ix_{name}_{c}", name, [c])


def upgrade() -> None:
    op.add_column("seal_seals", sa.Column("commit_alg", sa.String(length=40), nullable=False, server_default="sha256"))
    op.add_column("seal_seals", sa.Column("salt_sealed", sa.Text(), nullable=True))
    op.add_column("seal_seals", sa.Column("origin", sa.String(length=16), nullable=False, server_default="system"))
    _table("seal_people", [_col("seal_id"), _col("user_id"), _col("role", 16)], ["seal_id", "user_id", "role"],
           ["seal_id", "user_id"], times=False)
    op.add_column("ledger_agreements", sa.Column("ended_by", sa.String(length=64), nullable=True))
    op.add_column("ledger_agreements", sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("ledger_agreements", sa.Column("end_reason", sa.String(length=1000), nullable=False, server_default=""))
    op.add_column("ledger_agreement_versions", sa.Column("sealed_text", sa.Text(), nullable=True))
    op.add_column("ledger_agreement_versions", sa.Column("returned", JSON, nullable=True))
    op.add_column("ledger_signatures", sa.Column("content_sha256", sa.String(length=64), nullable=True))
    op.add_column("cleantitle_reports", sa.Column("basis", JSON, nullable=True))
    _table("ipregistry_people", [_col("item_id"), _col("item_type", 8), _col("user_id"), _col("role", 16)],
           ["item_id", "user_id", "role"], ["item_id", "user_id"])
    _table("ipregistry_versions", [_col("item_id"), sa.Column("version", sa.Integer(), nullable=False), _col("sha256"),
                                   _col("seal_id", nullable=True), _col("note", 1000), _col("created_by", nullable=True)],
           ["item_id", "version"], ["item_id", "sha256"])
    _table("ipregistry_changes", [_col("title_id"), _col("kind", 16), _col("proposed_by"), sa.Column("payload", JSON, nullable=False),
                                  sa.Column("needed", JSON, nullable=False), sa.Column("agreed", JSON, nullable=False),
                                  _col("status", 16), _col("base")], [], ["title_id", "proposed_by", "status"])
    _index_people()


def _load(value: object) -> object:
    return json.loads(value) if isinstance(value, str) else value


def _index_people() -> None:
    """Existing records and titles: who is named on them (the module keeps this in step from now on)."""
    bind = op.get_bind()
    people = sa.table("ipregistry_people", *[sa.column(c) for c in ("id", "item_id", "item_type", "user_id", "role")],
                      sa.column("created_at", sa.DateTime(timezone=True)), sa.column("updated_at", sa.DateTime(timezone=True)))
    rows: set[tuple[str, str, str, str]] = set()
    for rid, contributors in bind.execute(sa.text("SELECT id, contributors FROM ipregistry_records")):
        rows |= {(rid, "record", c["user_id"], "contributor") for c in _load(contributors) or [] if c.get("user_id")}
    for tid, by, owners, meta in bind.execute(sa.text("SELECT id, created_by, owners, meta FROM ipregistry_titles")):
        rows |= {(tid, "title", o["user_id"], "owner") for o in _load(owners) or [] if o.get("user_id")}
        rows |= {(tid, "title", c, "contributor") for c in (_load(meta) or {}).get("contributor_ids", []) if c}
        if by != "(deleted account)":
            rows.add((tid, "title", by, "creator"))
    now = datetime.now(UTC)
    if rows:
        op.bulk_insert(people, [{"id": uuid.uuid4().hex, "item_id": i, "item_type": t, "user_id": u, "role": r,
                                 "created_at": now, "updated_at": now} for i, t, u, r in sorted(rows)])


def downgrade() -> None:
    for name in ("ipregistry_changes", "ipregistry_versions", "ipregistry_people", "seal_people"):
        op.drop_table(name)
    for table, column in (("cleantitle_reports", "basis"), ("ledger_signatures", "content_sha256"), ("ledger_agreement_versions", "returned"),
                          ("ledger_agreement_versions", "sealed_text"), ("ledger_agreements", "end_reason"),
                          ("ledger_agreements", "ended_at"), ("ledger_agreements", "ended_by"), ("seal_seals", "origin"),
                          ("seal_seals", "salt_sealed"), ("seal_seals", "commit_alg")):
        op.drop_column(table, column)
