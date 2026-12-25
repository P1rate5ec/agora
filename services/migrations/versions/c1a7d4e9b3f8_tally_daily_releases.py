"""tally: tallies as daily snapshots, questions that end, cached group vectors, one count per person.

Existing open questions count as already sent, are looked at on the next worker run and end 30 days from now. Existing
notes are not readable by the group's AI until their writer agrees.

Revision ID: c1a7d4e9b3f8
Revises: c6a1d9e4f2b7
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "c1a7d4e9b3f8"
down_revision = "c6a1d9e4f2b7"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "tally_group_index",
        sa.Column("group_id", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("text_hash", sa.String(length=64), nullable=False),
        sa.Column("source_at", TS, nullable=False),
        sa.Column("vector", agora.core.db.EmbeddingType(), nullable=True),
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
    )
    op.create_index("ix_tally_group_index_group_id", "tally_group_index", ["group_id"], unique=True)
    op.create_table(
        "tally_responders",
        sa.Column("question_id", sa.String(length=64), nullable=False),
        sa.Column("person_key", sa.String(length=64), nullable=False),
        sa.Column("id", sa.String(length=64), primary_key=True),
    )
    op.create_index("uq_tally_responders_question_person", "tally_responders", ["question_id", "person_key"], unique=True)

    op.add_column("tally_group_settings", sa.Column("topics_only", sa.Boolean(), nullable=False, server_default="false"))
    op.add_column("tally_notes", sa.Column("ai_ok", sa.Boolean(), nullable=False, server_default="false"))
    op.create_index("ix_tally_notes_created_by", "tally_notes", ["created_by"])

    op.add_column("tally_questions", sa.Column("routed_at", TS, nullable=True))
    op.add_column("tally_questions", sa.Column("expires_at", TS, nullable=True))
    op.add_column("tally_questions", sa.Column("closed_at", TS, nullable=True))
    op.add_column("tally_questions", sa.Column("next_look_at", TS, nullable=True))
    op.add_column("tally_questions", sa.Column("shown", agora.core.db.JSONType(), nullable=True))
    op.add_column("tally_questions", sa.Column("shown_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("tally_questions", sa.Column("shown_at", TS, nullable=True))
    now = datetime.now(UTC)
    op.get_bind().execute(
        sa.text("UPDATE tally_questions SET routed_at = created_at, expires_at = :later, next_look_at = :now, "
                "closed_at = CASE WHEN status <> 'open' THEN updated_at END")
        .bindparams(sa.bindparam("later", now + timedelta(days=30), type_=TS), sa.bindparam("now", now, type_=TS)))
    with op.batch_alter_table("tally_questions") as batch:
        batch.alter_column("expires_at", existing_type=TS, nullable=False)
    op.create_index("ix_tally_questions_status", "tally_questions", ["status"])
    op.create_index("ix_tally_questions_next_look_at", "tally_questions", ["next_look_at"])

    op.execute("DELETE FROM tally_deliveries WHERE id NOT IN "
               "(SELECT min(id) FROM tally_deliveries GROUP BY question_id, group_id)")
    op.create_index("uq_tally_deliveries_question_group", "tally_deliveries", ["question_id", "group_id"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_tally_deliveries_question_group", table_name="tally_deliveries")
    op.drop_index("ix_tally_questions_next_look_at", table_name="tally_questions")
    op.drop_index("ix_tally_questions_status", table_name="tally_questions")
    for col in ("shown_at", "shown_count", "shown", "next_look_at", "closed_at", "expires_at", "routed_at"):
        op.drop_column("tally_questions", col)
    op.drop_index("ix_tally_notes_created_by", table_name="tally_notes")
    op.drop_column("tally_notes", "ai_ok")
    op.drop_column("tally_group_settings", "topics_only")
    op.drop_table("tally_responders")
    op.drop_table("tally_group_index")
