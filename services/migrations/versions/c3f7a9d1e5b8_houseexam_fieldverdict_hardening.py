"""houseexam + fieldverdict: queued runs, sealed endpoint keys, one-time downloads; one open match-up per judge,
stored rankings, queued answer collection. Existing rows survive (server defaults).

Revision ID: c3f7a9d1e5b8
Revises: c3f7a9d1e6b4
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c3f7a9d1e5b8"
down_revision = "c3f7a9d1e6b4"
branch_labels = None
depends_on = None

_OPEN = sa.text("status = 'open'")


def _json() -> sa.types.TypeEngine:
    from agora.core.db import JSONType

    return JSONType()


def _stamps() -> list[sa.Column]:
    return [sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False)]


RUN = [
    sa.Column("plan", _json(), nullable=False, server_default="[]"),
    sa.Column("ai_grading", sa.Boolean(), nullable=False, server_default=sa.false()),
    sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
    sa.Column("next_at", sa.DateTime(timezone=True), nullable=False, server_default="2026-01-01 00:00:00+00"),
    sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("self_reported", sa.Boolean(), nullable=False, server_default=sa.false()),
    sa.Column("confirmed_by", sa.String(length=64), nullable=True),
]
ENDPOINT = [
    sa.Column("secret", sa.Text(), nullable=False, server_default=""),
    sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
]
MODEL = [
    sa.Column("api_style", sa.String(length=16), nullable=False, server_default=""),
    sa.Column("base_url", sa.String(length=300), nullable=False, server_default=""),
    sa.Column("model_name", sa.String(length=120), nullable=False, server_default=""),
    sa.Column("secret", sa.Text(), nullable=False, server_default=""),
]
MATCHUP = [
    sa.Column("status", sa.String(length=16), nullable=False, server_default="void"),
    sa.Column("counted", sa.Boolean(), nullable=False, server_default=sa.true()),
    sa.Column("pair_key", sa.String(length=80), nullable=True),
    sa.Column("skip_reason", sa.String(length=24), nullable=False, server_default=""),
    sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
]
ADDED = {"houseexam_runs": RUN, "houseexam_endpoints": ENDPOINT, "fieldverdict_models": MODEL,
         "fieldverdict_matchups": MATCHUP,
         "fieldverdict_conflicts": [sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True)]}


def upgrade() -> None:
    for table, columns in ADDED.items():
        for c in columns:
            op.add_column(table, c.copy())
    op.create_index("ix_houseexam_runs_status", "houseexam_runs", ["status"])
    op.create_index("ix_houseexam_runs_next_at", "houseexam_runs", ["next_at"])
    # marks uploaded from a group's own server were always one member's word
    op.execute("UPDATE houseexam_runs SET self_reported = true WHERE provider = 'group_server'")
    # endpoints named a server setting that held their key; keys are now stored sealed, so they must be added again
    op.execute("UPDATE houseexam_endpoints SET secret_env = ''")
    op.execute("UPDATE fieldverdict_matchups SET status = 'voted', closed_at = updated_at WHERE choice IS NOT NULL")
    op.create_index("ix_fieldverdict_matchups_question_id", "fieldverdict_matchups", ["question_id"])
    op.create_index("uq_fieldverdict_matchups_open", "fieldverdict_matchups", ["voter_id", "field"], unique=True,
                    postgresql_where=_OPEN, sqlite_where=_OPEN)
    op.create_index("uq_fieldverdict_matchups_pair", "fieldverdict_matchups", ["voter_id", "pair_key"], unique=True)
    op.create_table(
        "houseexam_bundles",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("exam_id", sa.String(length=64), sa.ForeignKey("houseexam_exams.id"), nullable=False),
        sa.Column("exam_version", sa.Integer(), nullable=False),
        sa.Column("plan", _json(), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.Column("issued_to", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_run_id", sa.String(length=64), nullable=True),
        *_stamps(),
    )
    op.create_index("ix_houseexam_bundles_exam_id", "houseexam_bundles", ["exam_id"])
    op.create_table(
        "fieldverdict_boards",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("field", sa.String(length=80), nullable=False, unique=True),
        sa.Column("data", _json(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        *_stamps(),
    )
    op.create_table(
        "fieldverdict_collections",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("field", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("requested_by", sa.String(length=64), nullable=False),
        sa.Column("made", sa.Integer(), nullable=False),
        sa.Column("failures", _json(), nullable=False),
        sa.Column("note", sa.String(length=300), nullable=False),
        *_stamps(),
    )
    op.create_index("ix_fieldverdict_collections_field", "fieldverdict_collections", ["field"])
    op.create_index("ix_fieldverdict_collections_status", "fieldverdict_collections", ["status"])


def downgrade() -> None:
    for table in ("fieldverdict_collections", "fieldverdict_boards", "houseexam_bundles"):
        op.drop_table(table)
    for name in ("uq_fieldverdict_matchups_pair", "uq_fieldverdict_matchups_open", "ix_fieldverdict_matchups_question_id"):
        op.drop_index(name, table_name="fieldverdict_matchups")
    for name in ("ix_houseexam_runs_next_at", "ix_houseexam_runs_status"):
        op.drop_index(name, table_name="houseexam_runs")
    for table, columns in ADDED.items():
        with op.batch_alter_table(table) as batch:
            for c in reversed(columns):
                batch.drop_column(c.name)
