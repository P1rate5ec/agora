"""paperrooms and labrefs: member summaries, meeting choices and switches; delayed one-off-name conversations.
Expand-only: every new column is nullable or has a default the old code can live with.

Revision ID: c3a7f1d5e9b2
Revises: c7d2f4a9e1b6
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c3a7f1d5e9b2"
down_revision = "c7d2f4a9e1b6"
branch_labels = None
depends_on = None


def _str(name: str, length: int, default: str | None = None) -> sa.Column:
    return sa.Column(name, sa.String(length=length), nullable=default is None, server_default=default)


def _flag(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false())


def _when(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _new_columns() -> dict[str, list[sa.Column]]:
    return {
        "paperrooms_rooms": [
            _str("openalex_id", 32), _str("audience", 16, "mine"), _str("details_source", 16, "found"),
            _str("summary_state", 16, "ready"), _flag("questions_ai"),
            sa.Column("member_summary", sa.Text(), nullable=False, server_default=""), _str("member_summary_by", 64)],
        "paperrooms_clubs": [_flag("auto_schedule"), _str("timezone", 64, "UTC")],
        "paperrooms_sessions": [_str("chosen_by", 16, "auto")],
        "labrefs_labs": [_str("institution", 200, ""), _flag("hidden"), _flag("pool_open"), _when("pool_checked_at")],
        "labrefs_affiliations": [_when("verified_at")],
        "labrefs_inquiries": [_str("alias", 60, "")],
        "labrefs_threads": [_when("release_at"), _flag("released"), _when("answers_release_at"), _flag("answers_released"),
                            _when("reported_at"), _when("closing_at"), _flag("closing_take_back")],
        "labrefs_messages": [_when("release_at"), _flag("released")],
    }


INDEXED = ("labrefs_threads", "labrefs_messages")  # release_at: the hourly job looks for what is due


def upgrade() -> None:
    for table, columns in _new_columns().items():
        for column in columns:
            op.add_column(table, column)
    for table in INDEXED:
        op.create_index(f"ix_{table}_release_at", table, ["release_at"])
    op.create_table(
        "paperrooms_member_prefs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("ref_id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "kind", "ref_id", name="uq_paperrooms_member_prefs"),
    )
    op.create_index("ix_paperrooms_member_prefs_user_id", "paperrooms_member_prefs", ["user_id"])
    op.create_index("ix_paperrooms_member_prefs_ref_id", "paperrooms_member_prefs", ["ref_id"])
    op.create_table(
        "labrefs_barred",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_labrefs_barred_user_id", "labrefs_barred", ["user_id"], unique=True)

    # Existing clubs keep meeting by themselves; only new ones start with "an organiser sets each meeting".
    op.execute(sa.text("UPDATE paperrooms_clubs SET auto_schedule = :yes").bindparams(sa.bindparam("yes", True, sa.Boolean())))
    # Two sentences used to be stored where a summary belongs. They are states now.
    op.execute("UPDATE paperrooms_rooms SET summary_state = 'no_abstract', summary = '' WHERE summary LIKE 'No abstract was available%'")
    op.execute("UPDATE paperrooms_rooms SET summary_state = 'unavailable', summary = '' WHERE summary LIKE 'An AI summary could not%'")
    op.execute("UPDATE labrefs_labs SET pi_orcid = UPPER(pi_orcid)")
    # What people in a conversation have already read stays readable.
    for stmt in ("UPDATE labrefs_threads SET released = :yes, answers_released = :yes", "UPDATE labrefs_messages SET released = :yes"):
        op.execute(sa.text(stmt).bindparams(sa.bindparam("yes", True, sa.Boolean())))


def downgrade() -> None:
    op.drop_table("labrefs_barred")
    op.drop_table("paperrooms_member_prefs")
    for table in INDEXED:
        op.drop_index(f"ix_{table}_release_at", table_name=table)
    for table, columns in _new_columns().items():
        for column in reversed(columns):
            op.drop_column(table, column.name)
