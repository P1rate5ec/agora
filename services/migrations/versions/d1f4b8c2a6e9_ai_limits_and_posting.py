"""agents: percent of the overall AI limit admins were told about. byoagent: posting after reading. Expand-only.

Revision ID: d1f4b8c2a6e9
Revises: c7a3d9e1f4b6
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d1f4b8c2a6e9"
down_revision = "c7a3d9e1f4b6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("agents_budget_counters") as b:
        b.add_column(sa.Column("alerted", sa.Integer(), server_default="0", nullable=False))
    with op.batch_alter_table("byoagent_agents") as b:
        b.add_column(sa.Column("read_members_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("post_after_reading", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("byoagent_agents") as b:
        b.drop_column("post_after_reading")
        b.drop_column("read_members_at")
    with op.batch_alter_table("agents_budget_counters") as b:
        b.drop_column("alerted")
