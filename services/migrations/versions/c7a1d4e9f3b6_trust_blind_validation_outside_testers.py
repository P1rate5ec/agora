"""Blind Validation and Outside Testers: key custody, deadlines, publication, arbiter consent, sealed-room questions,
answer and public dates. Expand-only: new columns have server defaults or are nullable, existing rows stay as they are.

Revision ID: c7a1d4e9f3b6
Revises: c3f7a9d1e5b8
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agora.core.db import JSONType

revision = "c7a1d4e9f3b6"
down_revision = "c3f7a9d1e5b8"
branch_labels = None
depends_on = None

When = sa.DateTime(timezone=True)


def _str(name: str, n: int) -> sa.Column:
    return sa.Column(name, sa.String(n), nullable=True)


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), server_default="", nullable=False)


def _int(name: str, default: str = "0") -> sa.Column:
    return sa.Column(name, sa.Integer(), server_default=default, nullable=False)


def _bool(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), server_default=sa.false(), nullable=False)


def _json(name: str, default: str) -> sa.Column:
    return sa.Column(name, JSONType(), server_default=default, nullable=False)


def _when(*names: str) -> list[sa.Column]:
    return [sa.Column(n, When, nullable=True) for n in names]


def _new() -> dict[str, list[sa.Column]]:
    return {
        "blindvalidation_studies": [
            sa.Column("custody", sa.String(8), server_default="agora", nullable=False), _str("commitment", 64),
            _str("opening_key", 128), _bool("prediction_withheld"), _int("protocol_version"), _text("change_request"),
            _json("past_lab_ids", "[]"), _str("payment_state", 16), _json("readings", "{}"), _text("ended_note"),
            _str("reminded_for", 48),
            *_when("prediction_sealed_at", "invited_at", "team_terms_at", "lab_terms_at", "funded_at", "result_at",
                   "open_by", "publish_at", "published_at", "ended_at")],
        "outsidetesters_programmes": [
            sa.Column("arbiter_status", sa.String(16), server_default="nominated", nullable=False),
            _int("triage_days", "14"), _str("target_seal_id", 64), _str("target_sha256", 64), _str("target_by", 64),
            _int("target_version"), *_when("closed_at")],
        "outsidetesters_enrollments": [_text("note"), *_when("decided_at")],
        "outsidetesters_sessions": [_bool("real"), _int("probes"), *_when("expires_at", "closed_at")],
        "outsidetesters_findings": [
            _json("evidence", "[]"), _str("suggested_duplicate_of", 64), _text("triage_note"), _str("dispute_kind", 16),
            _text("dispute_statement"), _text("arbiter_note"), _bool("details_public"),
            sa.Column("payout_state", sa.String(16), server_default="none", nullable=False), _str("extra_deal_id", 64),
            sa.Column("reminded", sa.String(64), server_default="", nullable=False),
            *_when("triage_due_at", "triaged_at", "disputed_at", "dispute_due_at", "decided_at")],
    }


def upgrade() -> None:
    for table, cols in _new().items():
        for c in cols:
            op.add_column(table, c)
    with op.batch_alter_table("outsidetesters_programmes") as b:
        b.alter_column("status", existing_type=sa.String(16), type_=sa.String(20), existing_nullable=False)
        b.create_index("ix_outsidetesters_programmes_arbiter_id", ["arbiter_id"])
    # one row per tester and programme from now on: keep one of any double
    op.execute("DELETE FROM outsidetesters_enrollments WHERE id NOT IN (SELECT keep FROM (SELECT MAX(id) AS keep FROM "
               "outsidetesters_enrollments GROUP BY programme_id, tester_id) k)")
    with op.batch_alter_table("outsidetesters_enrollments") as b:
        b.create_unique_constraint("uq_outsidetesters_enrollment", ["programme_id", "tester_id"])
    op.create_table(
        "outsidetesters_probes",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("session_id", sa.String(64), nullable=False),
        sa.Column("programme_id", sa.String(64), nullable=False),
        sa.Column("tester_id", sa.String(64), nullable=False),
        sa.Column("target_sha256", sa.String(64), nullable=False),
        sa.Column("input_sha256", sa.String(64), nullable=False),
        sa.Column("output_sha256", sa.String(64), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("real", sa.Boolean(), nullable=False),
        sa.Column("created_at", When, nullable=False),
        sa.Column("updated_at", When, nullable=False),
    )
    for c in ("session_id", "programme_id", "tester_id"):
        op.create_index(f"ix_outsidetesters_probes_{c}", "outsidetesters_probes", [c])


def downgrade() -> None:
    op.drop_table("outsidetesters_probes")
    with op.batch_alter_table("outsidetesters_enrollments") as b:
        b.drop_constraint("uq_outsidetesters_enrollment", type_="unique")
    op.execute("UPDATE outsidetesters_programmes SET status = 'open' WHERE status = 'awaiting_arbiter'")
    with op.batch_alter_table("outsidetesters_programmes") as b:
        b.drop_index("ix_outsidetesters_programmes_arbiter_id")
        b.alter_column("status", existing_type=sa.String(20), type_=sa.String(16), existing_nullable=False)
    for table, cols in _new().items():
        with op.batch_alter_table(table) as b:
            for c in cols:
                b.drop_column(c.name)
