"""referee, score, travelinganalysis: time limits, one row per side, own file lists, datasets. Expand-only.

Existing rows survive: new columns are nullable or have a server default. Before the unique rules are added, exact
repeats are resolved without losing a run: a repeated (origin, origin_ref) keeps the reference on its oldest check, and
a repeated secret row for one side keeps the oldest.

Revision ID: c3f7a9d1e6b4
Revises: c3f7a1d9e5b2
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c3f7a9d1e6b4"
down_revision = "c3f7a1d9e5b2"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _dedupe() -> None:
    op.execute("""UPDATE referee_sessions SET origin_ref = NULL WHERE origin_ref IS NOT NULL AND EXISTS (
        SELECT 1 FROM referee_sessions o WHERE o.origin = referee_sessions.origin
        AND o.origin_ref = referee_sessions.origin_ref AND (o.created_at < referee_sessions.created_at
        OR (o.created_at = referee_sessions.created_at AND o.id < referee_sessions.id)))""")
    op.execute("""DELETE FROM referee_secrets WHERE EXISTS (
        SELECT 1 FROM referee_secrets o WHERE o.session_id = referee_secrets.session_id
        AND o.side = referee_secrets.side AND (o.created_at < referee_secrets.created_at
        OR (o.created_at = referee_secrets.created_at AND o.id < referee_secrets.id)))""")


def upgrade() -> None:
    _dedupe()
    with op.batch_alter_table("referee_sessions") as t:
        t.add_column(sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
        t.create_index("ix_referee_sessions_expires_at", ["expires_at"])
        t.create_unique_constraint("uq_referee_sessions_origin_ref", ["origin", "origin_ref"])
    with op.batch_alter_table("referee_secrets") as t:
        t.create_unique_constraint("uq_referee_secrets_session_side", ["session_id", "side"])
    with op.batch_alter_table("score_proposals") as t:
        t.add_column(sa.Column("asked_by", sa.String(length=64), nullable=True))
        t.add_column(sa.Column("files", JSON, nullable=False, server_default="{}"))
        t.add_column(sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))
        t.add_column(sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
        t.create_index("ix_score_proposals_status", ["status"])
        t.create_index("ix_score_proposals_session_id", ["session_id"])
    with op.batch_alter_table("travelinganalysis_packages") as t:
        t.add_column(sa.Column("code_files", JSON, nullable=False, server_default="[]"))
        t.add_column(sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
        t.create_index("ix_travelinganalysis_packages_expires_at", ["expires_at"])
        t.create_index("ix_travelinganalysis_packages_data_ref", ["data_ref"])
    op.create_table(
        "travelinganalysis_datasets",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("owner_group_id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("listed", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("files", JSON, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_travelinganalysis_datasets_owner_group_id", "travelinganalysis_datasets", ["owner_group_id"])


def downgrade() -> None:
    op.drop_table("travelinganalysis_datasets")
    with op.batch_alter_table("travelinganalysis_packages") as t:
        t.drop_index("ix_travelinganalysis_packages_data_ref")
        t.drop_index("ix_travelinganalysis_packages_expires_at")
        t.drop_column("expires_at")
        t.drop_column("code_files")
    with op.batch_alter_table("score_proposals") as t:
        t.drop_index("ix_score_proposals_session_id")
        t.drop_index("ix_score_proposals_status")
        for c in ("expires_at", "attempts", "files", "asked_by"):
            t.drop_column(c)
    with op.batch_alter_table("referee_secrets") as t:
        t.drop_constraint("uq_referee_secrets_session_side", type_="unique")
    with op.batch_alter_table("referee_sessions") as t:
        t.drop_constraint("uq_referee_sessions_origin_ref", type_="unique")
        t.drop_index("ix_referee_sessions_expires_at")
        t.drop_column("expires_at")
