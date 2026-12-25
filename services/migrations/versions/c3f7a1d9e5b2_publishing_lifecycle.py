"""publishing: withdrawal, per-version author confirmation, resumable deposits, review drafts, DOI status, journal
board acceptance and per-submission consent. Expand-only; existing confirmations count for the newest version.

Revision ID: c3f7a1d9e5b2
Revises: b8c1e5f7a2d4
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agora.core.db import JSONType

revision = "c3f7a1d9e5b2"
down_revision = "b8c1e5f7a2d4"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def _s(name: str, n: int, default: str | None = None) -> sa.Column:
    if default is None:
        return sa.Column(name, sa.String(length=n), nullable=True)
    return sa.Column(name, sa.String(length=n), nullable=False, server_default=default)


def _b(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false())


def _new() -> dict[str, list[sa.Column]]:
    return {
        "publishing_manuscripts": [sa.Column("withdrawn_at", TS, nullable=True), _s("withdrawn_reason", 1000, "")],
        "publishing_versions": [sa.Column("signature", JSONType(), nullable=True)],
        "publishing_authors": [_s("confirmed_version_id", 64), _s("consent_submission_id", 64)],
        "publishing_deposits": [_s("error", 300, ""), _b("post_to_feed"),
                                sa.Column("attempts", sa.Integer(), nullable=False, server_default="0")],
        "publishing_invitations": [_s("version_id", 64), _b("reinvited"), _b("withdraw_requested"),
                                   sa.Column("draft", JSONType(), nullable=True)],
        "publishing_reviews": [_s("doi_status", 16, "none")],
        "publishing_journals": [sa.Column("description", sa.Text(), nullable=False, server_default="")],
        "publishing_board": [sa.Column("accepted_at", TS, nullable=True)],
        "publishing_submissions": [_s("origin", 8, "editor"), _s("doi_status", 16, "none"),
                                   sa.Column("published_at", TS, nullable=True)],
    }


def upgrade() -> None:
    for table, cols in _new().items():
        for c in cols:
            op.add_column(table, c)
    op.execute("""UPDATE publishing_authors SET confirmed_version_id = (
        SELECT v.id FROM publishing_versions v WHERE v.manuscript_id = publishing_authors.manuscript_id
        ORDER BY v.number DESC LIMIT 1) WHERE confirmed_at IS NOT NULL""")
    # Consent had no submission id: it counts for the manuscript's one accepted submission, if there is one.
    op.execute("""UPDATE publishing_authors SET consent_submission_id = (
        SELECT s.id FROM publishing_submissions s WHERE s.manuscript_id = publishing_authors.manuscript_id
        AND s.status = 'accepted' ORDER BY s.created_at DESC LIMIT 1) WHERE journal_consent""")
    op.create_index("uq_publishing_versions_number", "publishing_versions", ["manuscript_id", "number"], unique=True)
    live = sa.text("reviewer_id <> ''")
    op.create_index("uq_publishing_invitations_round", "publishing_invitations", ["manuscript_id", "reviewer_id", "round"],
                    unique=True, postgresql_where=live, sqlite_where=live)
    op.create_index("uq_publishing_board_member", "publishing_board", ["journal_id", "user_id"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_publishing_board_member", table_name="publishing_board")
    op.drop_index("uq_publishing_invitations_round", table_name="publishing_invitations")
    op.drop_index("uq_publishing_versions_number", table_name="publishing_versions")
    for table, cols in reversed(_new().items()):
        for c in reversed(cols):
            op.drop_column(table, c.name)
