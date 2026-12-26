"""ftlabs: plan versions, data source status, worker-run training jobs, model-bound results, history

Revision ID: f7b1c4d9e2a6
Revises: c1f7e3a9b5d2
Create Date: 2026-12-25 18:00:00
"""
import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "f7b1c4d9e2a6"
down_revision = "c1f7e3a9b5d2"
branch_labels = None
depends_on = None

J = agora.core.db.JSONType
TS = sa.DateTime(timezone=True)


def _s(name: str, n: int, default: str | None = None) -> sa.Column:
    return sa.Column(name, sa.String(n), nullable=default is None, server_default=default)


def _i(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), nullable=False, server_default="0")


def _t(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False, server_default="")


def _b(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false())


def _j(name: str, default: str) -> sa.Column:
    return sa.Column(name, J(), nullable=False, server_default=default)


def _ts(name: str) -> sa.Column:
    return sa.Column(name, TS, nullable=True)


def _new() -> dict[str, list[sa.Column]]:
    return {
        "ftlabs_engagements": [
            _s("lead_id", 64), _i("terms_version"), _t("plan_note"), _j("plan_spec", "{}"),
            _s("acceptance_mode", 16, "exam"), sa.Column("acceptance_exam_version", sa.Integer(), nullable=True),
            _j("acceptance_exam_items", "[]"), _s("agreed_terms_sha256", 64), _t("end_reason"),
            _s("accepted_job_id", 64), _s("accepted_sha256", 64), _s("accepted_by", 64), _ts("accepted_at"),
            _t("acceptance_note"), _ts("files_removed_at")],
        "ftlabs_sources": [_t("licence_note"), _s("status", 16, "active"), _ts("withdrawn_at"), _i("stored_bytes"),
                           _s("confirmed_by", 64)],
        "ftlabs_evals": [_s("job_id", 64), _s("weights_sha256", 64), _i("terms_version"), _i("exam_version"),
                         _s("recorded_by", 64, "")],
        "ftlabs_jobs": [_j("sources", "[]"), _i("terms_version"), _s("backend", 16, ""), _b("practice"), _i("progress"),
                        _i("attempts"), _b("cancel_requested"), _s("failure_code", 32, ""), _s("lease_owner", 64),
                        _ts("lease_until"), _ts("next_attempt_at"), _ts("started_at"), _ts("finished_at")],
        "ftlabs_handovers": [_s("job_id", 64), _s("registration", 16, "unavailable"), _i("unlinked_sources")],
    }


def upgrade() -> None:
    for table, cols in _new().items():
        for col in cols:
            op.add_column(table, col)
    op.execute("UPDATE ftlabs_sources SET confirmed_by = added_by")
    op.create_index("ix_ftlabs_sources_confirmed_by", "ftlabs_sources", ["confirmed_by"])
    op.create_index("ix_ftlabs_jobs_status", "ftlabs_jobs", ["status"])
    # One row per expert and lab, one hand-over per engagement: keep the oldest of any duplicates.
    op.execute("DELETE FROM ftlabs_staff WHERE id NOT IN (SELECT MIN(id) FROM ftlabs_staff GROUP BY lab_id, user_id)")
    op.execute("DELETE FROM ftlabs_handovers WHERE id NOT IN (SELECT MIN(id) FROM ftlabs_handovers GROUP BY engagement_id)")
    op.create_index("uq_ftlabs_staff_lab_user", "ftlabs_staff", ["lab_id", "user_id"], unique=True)
    op.create_index("uq_ftlabs_handovers_engagement", "ftlabs_handovers", ["engagement_id"], unique=True)
    op.create_table(
        "ftlabs_history",
        sa.Column("engagement_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("actor_id", sa.String(64), nullable=True),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("id", sa.String(64), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ftlabs_history_engagement_id", "ftlabs_history", ["engagement_id"])
    op.create_index("ix_ftlabs_history_actor_id", "ftlabs_history", ["actor_id"])


def downgrade() -> None:
    op.drop_table("ftlabs_history")
    op.drop_index("uq_ftlabs_handovers_engagement", "ftlabs_handovers")
    op.drop_index("uq_ftlabs_staff_lab_user", "ftlabs_staff")
    op.drop_index("ix_ftlabs_jobs_status", "ftlabs_jobs")
    op.drop_index("ix_ftlabs_sources_confirmed_by", "ftlabs_sources")
    for table, cols in _new().items():
        for col in reversed(cols):
            op.drop_column(table, col.name)
