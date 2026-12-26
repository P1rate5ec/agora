"""frontdesk: AI answers per desk, approval of the first answers, invited helpers, visitors on/off, ignored askers;
stored visitor-address hashes cleared (no longer written); what each reader was told about AI. coldread: named-thanks
consent, pairs kept apart, no title in seals, readings of deleted abstracts removed.

Revision ID: c7d2f4a9e1b6
Revises: c1a7e9d3b5f8
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c7d2f4a9e1b6"
down_revision = "c1a7e9d3b5f8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    d = "frontdesk_desks"
    op.add_column(d, sa.Column("ai_answers", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column(d, sa.Column("approve_first", sa.Integer(), nullable=False, server_default="5"))
    op.add_column(d, sa.Column("approved_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column(d, sa.Column("allow_anonymous", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("frontdesk_staff", sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(sa.text("UPDATE frontdesk_staff SET accepted_at = CURRENT_TIMESTAMP"))  # already helping: stays so
    op.add_column("frontdesk_questions", sa.Column("asker_blocked", sa.Boolean(), nullable=False, server_default=sa.false()))
    # Older questions: we do not know what the reader was told, so they are kept from the AI.
    op.add_column("frontdesk_questions", sa.Column("ai_ok", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute(sa.text("UPDATE frontdesk_questions SET ip_hash = '' WHERE ip_hash <> ''"))
    a = "coldread_assignments"
    op.add_column(a, sa.Column("thanks_ok", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column(a, sa.Column("avoid", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column(a, sa.Column("author_id", sa.String(length=64), nullable=True))
    op.create_index("ix_coldread_assignments_author_id", a, ["author_id"])
    op.execute(sa.text("UPDATE coldread_assignments SET author_id = (SELECT s.author_id FROM coldread_submissions s "
                       "WHERE s.id = coldread_assignments.submission_id)"))
    op.execute(sa.text("DELETE FROM coldread_readings WHERE submission_id NOT IN (SELECT id FROM coldread_submissions)"))
    op.execute(sa.text("UPDATE seal_seals SET meta = '{}' WHERE kind = 'coldread_abstract'"))


def downgrade() -> None:
    op.drop_index("ix_coldread_assignments_author_id", "coldread_assignments")
    op.drop_column("coldread_assignments", "author_id")
    op.drop_column("coldread_assignments", "avoid")
    op.drop_column("coldread_assignments", "thanks_ok")
    op.drop_column("frontdesk_questions", "asker_blocked")
    op.drop_column("frontdesk_questions", "ai_ok")
    op.drop_column("frontdesk_staff", "accepted_at")
    for name in ("allow_anonymous", "approved_count", "approve_first", "ai_answers"):
        op.drop_column("frontdesk_desks", name)
