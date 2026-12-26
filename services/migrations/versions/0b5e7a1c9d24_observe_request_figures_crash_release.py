"""observe: request figures, feature weeks, and app + release on error counts

Revision ID: 0b5e7a1c9d24
Revises: e83b51f0a9c6
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0b5e7a1c9d24"
down_revision = "e83b51f0a9c6"
branch_labels = None
depends_on = None

OLD = "uq_support_crash_counts_day_route_digest"
NEW = "uq_support_crash_counts_day_app_route_digest"


def _json() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "core_request_stats",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("hour", sa.String(13), nullable=False),
        sa.Column("method", sa.String(8), nullable=False),
        sa.Column("route", sa.String(160), nullable=False),
        sa.Column("module", sa.String(40), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("errors", sa.Integer(), nullable=False),
        sa.Column("buckets", _json(), nullable=False),
        sa.UniqueConstraint("hour", "method", "route", name="uq_core_request_stats_hour_method_route"),
    )
    op.create_index("ix_core_request_stats_hour", "core_request_stats", ["hour"])
    op.create_index("ix_core_request_stats_module", "core_request_stats", ["module"])
    op.create_table(
        "core_feature_switches",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("module", sa.String(40), nullable=False),
        sa.Column("channel", sa.String(8), nullable=False),
        sa.Column("switched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("summary", _json(), nullable=True),
    )
    op.create_index("ix_core_feature_switches_module", "core_feature_switches", ["module"])
    op.create_index("ix_core_feature_switches_switched_at", "core_feature_switches", ["switched_at"])
    op.create_table(
        "core_feature_users",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("switch_id", sa.String(64), nullable=False),
        sa.Column("member_hash", sa.String(64), nullable=False),
        sa.Column("acted", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("switch_id", "member_hash", name="uq_core_feature_users_switch_member"),
    )
    op.create_index("ix_core_feature_users_switch_id", "core_feature_users", ["switch_id"])
    with op.batch_alter_table("support_crash_counts") as t:
        t.add_column(sa.Column("platform", sa.String(8), nullable=False, server_default="web"))
        t.add_column(sa.Column("release", sa.String(40), nullable=False, server_default=""))
        t.drop_constraint(OLD, type_="unique")
        t.create_unique_constraint(NEW, ["day", "platform", "release", "route", "digest"])


def downgrade() -> None:
    op.execute("DELETE FROM support_crash_counts")  # daily error counts only; rows would clash without the release
    with op.batch_alter_table("support_crash_counts") as t:
        t.drop_constraint(NEW, type_="unique")
        t.drop_column("release")
        t.drop_column("platform")
        t.create_unique_constraint(OLD, ["day", "route", "digest"])
    op.drop_table("core_feature_users")
    op.drop_table("core_feature_switches")
    op.drop_table("core_request_stats")
