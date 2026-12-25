"""overmyshoulder: camera notice acknowledgement, helper joined time, one rating per person and session.

Revision ID: c5d8f1a3b7e9
Revises: b8c1e5f7a2d4
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c5d8f1a3b7e9"
down_revision = "b8c1e5f7a2d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    with op.batch_alter_table("overmyshoulder_requests") as b:
        b.add_column(sa.Column("camera_ack", json_type, nullable=False, server_default="{}"))
        b.add_column(sa.Column("helper_joined_at", sa.DateTime(timezone=True), nullable=True))
    # Keep the first rating where a race stored two, then make it impossible.
    op.execute("DELETE FROM overmyshoulder_ratings WHERE id NOT IN ("
               "SELECT MIN(id) FROM overmyshoulder_ratings GROUP BY request_id, rater_id)")
    with op.batch_alter_table("overmyshoulder_ratings") as b:
        b.create_unique_constraint("uq_overmyshoulder_rating_once", ["request_id", "rater_id"])


def downgrade() -> None:
    with op.batch_alter_table("overmyshoulder_ratings") as b:
        b.drop_constraint("uq_overmyshoulder_rating_once", type_="unique")
    with op.batch_alter_table("overmyshoulder_requests") as b:
        b.drop_column("helper_joined_at")
        b.drop_column("camera_ack")
