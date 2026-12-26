"""signedskills: key history, signed statements, published_at, separate re-check results, one install per place.

Skills signed under the earlier format are kept as drafts for their authors to sign again (the feature was never
switched on).

Revision ID: c1f7e3a9b5d2
Revises: d7a4c2e9b613
"""
from __future__ import annotations

import agora.core.db
import sqlalchemy as sa
from alembic import op

revision = "c1f7e3a9b5d2"
down_revision = "d7a4c2e9b613"
branch_labels = None
depends_on = None

CURRENT = sa.text("retired_at IS NULL")


def upgrade() -> None:
    for t in ("signatures", "installs", "revocations"):
        op.execute(sa.text(f"DELETE FROM signedskills_{t}"))
    op.execute(sa.text("UPDATE signedskills_versions SET tests_passed = false, test_results = NULL"))
    op.execute(sa.text("UPDATE signedskills_versions SET status = 'draft' WHERE status = 'published'"))
    op.execute(sa.text("DELETE FROM signedskills_keys WHERE id NOT IN (SELECT MIN(id) FROM signedskills_keys GROUP BY public_key)"))

    op.drop_index("ix_signedskills_keys_user_id", table_name="signedskills_keys")
    with op.batch_alter_table("signedskills_keys") as b:
        b.add_column(sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("retired_reason", sa.String(16), nullable=False, server_default=""))
        b.create_unique_constraint("uq_signedskills_keys_public_key", ["public_key"])
    op.create_index("ix_signedskills_keys_user_id", "signedskills_keys", ["user_id"])
    op.create_index("uq_signedskills_keys_current", "signedskills_keys", ["user_id"], unique=True,
                    postgresql_where=CURRENT, sqlite_where=CURRENT)

    op.add_column("signedskills_versions", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("signedskills_versions", sa.Column("test_runs", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("signedskills_versions", sa.Column("recheck_results", agora.core.db.JSONType(), nullable=True))

    op.add_column("signedskills_signatures", sa.Column("key_id", sa.String(64), nullable=False, server_default=""))
    op.add_column("signedskills_signatures", sa.Column("statement", agora.core.db.JSONType(), nullable=True))
    op.create_index("ix_signedskills_signatures_key_id", "signedskills_signatures", ["key_id"])

    with op.batch_alter_table("signedskills_installs") as b:
        b.add_column(sa.Column("skill_id", sa.String(64), nullable=False))
        b.drop_column("active")
        b.create_unique_constraint("uq_signedskills_installs_target", ["skill_id", "target_kind", "target_id"])

    op.add_column("signedskills_revocations", sa.Column("sha256", sa.String(64), nullable=False, server_default=""))
    op.add_column("signedskills_revocations", sa.Column("code", sa.String(24), nullable=False, server_default="author"))


def downgrade() -> None:
    op.drop_column("signedskills_revocations", "code")
    op.drop_column("signedskills_revocations", "sha256")
    with op.batch_alter_table("signedskills_installs") as b:
        b.drop_constraint("uq_signedskills_installs_target", type_="unique")
        b.add_column(sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()))
        b.drop_column("skill_id")
    with op.batch_alter_table("signedskills_installs") as b:
        b.alter_column("active", existing_type=sa.Boolean(), existing_nullable=False, server_default=None)
    op.drop_index("ix_signedskills_signatures_key_id", table_name="signedskills_signatures")
    op.drop_column("signedskills_signatures", "statement")
    op.drop_column("signedskills_signatures", "key_id")
    op.drop_column("signedskills_versions", "recheck_results")
    op.drop_column("signedskills_versions", "test_runs")
    op.drop_column("signedskills_versions", "published_at")
    op.drop_index("uq_signedskills_keys_current", table_name="signedskills_keys")
    op.drop_index("ix_signedskills_keys_user_id", table_name="signedskills_keys")
    op.execute(sa.text("DELETE FROM signedskills_keys WHERE retired_at IS NOT NULL"))
    with op.batch_alter_table("signedskills_keys") as b:
        b.drop_constraint("uq_signedskills_keys_public_key", type_="unique")
        b.drop_column("retired_reason")
        b.drop_column("retired_at")
    op.create_index("ix_signedskills_keys_user_id", "signedskills_keys", ["user_id"], unique=True)
