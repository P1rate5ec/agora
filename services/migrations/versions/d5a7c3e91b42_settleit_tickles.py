"""settleit: deadlines, fees, revised claims, result answers; tickles: branches, rewrites, evidence. Expand-only.

Revision ID: d5a7c3e91b42
Revises: b8c1e5f7a2d4
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d5a7c3e91b42"
down_revision = "b8c1e5f7a2d4"
branch_labels = None
depends_on = None


def _added() -> list[tuple[str, sa.Column]]:
    when = sa.DateTime(timezone=True)
    return [
        ("settleit_disputes", sa.Column("deadline_at", when, nullable=True)),
        ("settleit_disputes", sa.Column("fee_minor", sa.Integer(), nullable=True)),
        ("settleit_disputes", sa.Column("fee_currency", sa.String(8), nullable=False, server_default="")),
        ("settleit_disputes", sa.Column("cancel_requested_by", sa.String(64), nullable=True)),
        ("settleit_claims", sa.Column("revised", sa.Boolean(), nullable=False, server_default=sa.false())),
        ("settleit_results", sa.Column("evidence_url", sa.String(500), nullable=False, server_default="")),
        ("settleit_results", sa.Column("answers", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False, server_default="{}")),
        ("settleit_results", sa.Column("answer_by", when, nullable=True)),
        ("tickles_proposals", sa.Column("branch_id", sa.String(64), nullable=True)),
        ("tickles_proposals", sa.Column("branch_name", sa.String(80), nullable=False, server_default="")),
        ("tickles_proposals", sa.Column("replaces_canon_id", sa.String(64), nullable=True)),
        ("tickles_proposals", sa.Column("base_revision", sa.Integer(), nullable=True)),
        ("tickles_proposals", sa.Column("edited_at", when, nullable=True)),
        ("tickles_proposals", sa.Column("final_yes", sa.Integer(), nullable=True)),
        ("tickles_proposals", sa.Column("final_no", sa.Integer(), nullable=True)),
        ("tickles_proposals", sa.Column("final_threshold", sa.Integer(), nullable=True)),
        ("tickles_proposals", sa.Column("final_members", sa.Integer(), nullable=True)),
        ("tickles_canon", sa.Column("branch_id", sa.String(64), nullable=True)),
        ("tickles_canon", sa.Column("removed", sa.Boolean(), nullable=False, server_default=sa.false())),
        ("tickles_canon", sa.Column("revision", sa.Integer(), nullable=False, server_default="1")),
    ]


def _table(name: str, *cols: sa.Column, unique: tuple[str, ...], indexes: tuple[str, ...]) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.String(length=64), primary_key=True),
        *cols,
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(*unique),
    )
    for col in indexes:
        op.create_index(f"ix_{name}_{col}", name, [col])


def _s(name: str, length: int = 64) -> sa.Column:
    return sa.Column(name, sa.String(length), nullable=False)


NEW_TABLES = ("tickles_branches", "tickles_revisions", "tickles_evidence", "tickles_evidence_votes")


def upgrade() -> None:
    for table, column in _added():
        op.add_column(table, column)
    _table("tickles_branches", _s("tickle_id"), _s("name", 80), _s("from_canon_id"), _s("created_by"),
           unique=("tickle_id", "name"), indexes=("tickle_id",))
    _table("tickles_revisions", _s("canon_id"), sa.Column("revision", sa.Integer(), nullable=False), _s("author_id"),
           sa.Column("by_agent", sa.Boolean(), nullable=False), sa.Column("text", sa.Text(), nullable=False),
           unique=("canon_id", "revision"), indexes=("canon_id", "author_id"))
    _table("tickles_evidence", _s("tickle_id"), _s("user_id"), _s("url", 500), _s("title", 200), _s("note", 1000),
           _s("direction", 8), unique=("tickle_id", "url"), indexes=("tickle_id", "user_id"))
    _table("tickles_evidence_votes", _s("evidence_id"), _s("user_id"), _s("verdict", 8),
           unique=("evidence_id", "user_id"), indexes=("evidence_id", "user_id"))


def downgrade() -> None:
    for name in reversed(NEW_TABLES):
        op.drop_table(name)
    for table, column in reversed(_added()):
        with op.batch_alter_table(table) as batch:
            batch.drop_column(column.name)
