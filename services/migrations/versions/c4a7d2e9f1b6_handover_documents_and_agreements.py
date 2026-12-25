"""handover: document versions, filed text, AI consent, board listings, credit agreements

Revision ID: c4a7d2e9f1b6
Revises: b8c1e5f7a2d4
Create Date: 2026-12-25

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4a7d2e9f1b6"
down_revision: str | Sequence[str] | None = "b8c1e5f7a2d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UNFINISHED = sa.text("status IN ('open', 'review')")


def _stamps() -> list[sa.Column]:
    return [sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False)]


def _false(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), server_default=sa.false(), nullable=False)


def upgrade() -> None:
    with op.batch_alter_table("handover_interviews") as t:
        t.add_column(sa.Column("saved_answer", sa.Text(), nullable=True))
        t.add_column(_false("use_ai"))
        t.add_column(sa.Column("version", sa.Integer(), server_default=sa.text("0"), nullable=False))
        t.add_column(sa.Column("filed_text", sa.Text(), nullable=True))
        t.add_column(_false("filed_by_ai"))
        t.add_column(sa.Column("filed_version", sa.Integer(), nullable=True))
        t.add_column(sa.Column("filed_at", sa.DateTime(timezone=True), nullable=True))
    # Documents approved before this change were visible to their group: keep them so.
    op.execute("UPDATE handover_interviews SET filed_text = draft, filed_by_ai = draft_by_ai, filed_version = 0, "
               "filed_at = updated_at WHERE status = 'approved'")
    op.create_index("uq_handover_interviews_unfinished", "handover_interviews", ["group_id", "leaver_id"],
                    unique=True, postgresql_where=_UNFINISHED, sqlite_where=_UNFINISHED)
    with op.batch_alter_table("handover_projects") as t:
        t.add_column(_false("on_board"))
        t.add_column(sa.Column("rights_confirmed_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("handover_matches") as t:
        t.add_column(sa.Column("terms_version", sa.Integer(), server_default=sa.text("0"), nullable=False))
        t.create_unique_constraint("uq_handover_matches_person", ["project_id", "user_id"])
    op.create_table(
        "handover_versions",
        sa.Column("interview_id", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("by_ai", sa.Boolean(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("interview_id", "version", name="uq_handover_versions_number"),
    )
    op.create_index(op.f("ix_handover_versions_interview_id"), "handover_versions", ["interview_id"])
    op.create_table(
        "handover_agreements",
        sa.Column("project_id", sa.String(length=64), nullable=False),
        sa.Column("match_id", sa.String(length=64), nullable=False),
        sa.Column("finisher_id", sa.String(length=64), nullable=False),
        sa.Column("proposed_by", sa.String(length=64), nullable=False),
        sa.Column("terms", sa.Text(), nullable=False),
        sa.Column("ledger_entry_id", sa.String(length=64), nullable=True),
        *_stamps(),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("project_id", "match_id", "finisher_id"):
        op.create_index(op.f(f"ix_handover_agreements_{column}"), "handover_agreements", [column])


def downgrade() -> None:
    op.drop_table("handover_agreements")
    op.drop_table("handover_versions")
    with op.batch_alter_table("handover_matches") as t:
        t.drop_constraint("uq_handover_matches_person", type_="unique")
        t.drop_column("terms_version")
    with op.batch_alter_table("handover_projects") as t:
        t.drop_column("rights_confirmed_at")
        t.drop_column("on_board")
    op.drop_index("uq_handover_interviews_unfinished", table_name="handover_interviews")
    with op.batch_alter_table("handover_interviews") as t:
        for column in ("filed_at", "filed_version", "filed_by_ai", "filed_text", "version", "use_ai", "saved_answer"):
            t.drop_column(column)
