"""proam: one live claim, one open submission and one credit per pair; reminder and decision times.

Revision ID: c3a9f0d17b62
Revises: f1a7c3e95b20
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c3a9f0d17b62"
down_revision = "f1a7c3e95b20"
branch_labels = None
depends_on = None

LIVE = "status IN ('pending','assigned','accepted') AND user_id <> 'deleted'"
OPEN = "status = 'submitted'"
KEPT = "user_id <> 'deleted'"


def _index(name: str, table: str, cols: list[str], where: str) -> None:
    op.create_index(name, table, cols, unique=True, postgresql_where=sa.text(where), sqlite_where=sa.text(where))


def upgrade() -> None:
    op.add_column("proam_submissions", sa.Column("reminders", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("proam_submissions", sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True))
    # Rows that raced past the old checks: keep one (an accepted claim first), close the others.
    op.execute(f"UPDATE proam_claims SET status = 'withdrawn' WHERE {LIVE} AND status <> 'accepted' AND EXISTS ("
               "SELECT 1 FROM proam_claims o WHERE o.request_id = proam_claims.request_id "
               "AND o.user_id = proam_claims.user_id AND o.id <> proam_claims.id "
               "AND (o.status = 'accepted' OR (o.status IN ('pending','assigned') AND o.id < proam_claims.id)))")
    op.execute("UPDATE proam_claims SET status = 'withdrawn' WHERE user_id <> 'deleted' AND status = 'accepted' AND id NOT IN ("
               "SELECT MIN(id) FROM proam_claims WHERE status = 'accepted' GROUP BY request_id, user_id)")
    op.execute(f"UPDATE proam_submissions SET status = 'withdrawn' WHERE {OPEN} AND id NOT IN ("
               f"SELECT MIN(id) FROM proam_submissions WHERE {OPEN} GROUP BY claim_id)")
    op.execute(f"DELETE FROM proam_credits WHERE {KEPT} AND id NOT IN ("
               f"SELECT MIN(id) FROM proam_credits WHERE {KEPT} GROUP BY user_id, request_id)")
    _index("uq_proam_claims_live", "proam_claims", ["request_id", "user_id"], LIVE)
    _index("uq_proam_submissions_open", "proam_submissions", ["claim_id"], OPEN)
    _index("uq_proam_credits_once", "proam_credits", ["user_id", "request_id"], KEPT)


def downgrade() -> None:
    op.drop_index("uq_proam_credits_once", table_name="proam_credits")
    op.drop_index("uq_proam_submissions_open", table_name="proam_submissions")
    op.drop_index("uq_proam_claims_live", table_name="proam_claims")
    with op.batch_alter_table("proam_submissions") as batch:
        batch.drop_column("decided_at")
        batch.drop_column("reminders")
