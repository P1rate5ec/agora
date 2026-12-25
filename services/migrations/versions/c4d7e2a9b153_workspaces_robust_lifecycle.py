"""workspaces: one live workspace per group, server kind and access, create/check/end bookkeeping, agent firewall

Revision ID: c4d7e2a9b153
Revises: c3a8f1e5d7b2
Create Date: 2026-12-25
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4d7e2a9b153"
down_revision: str | Sequence[str] | None = "c3a8f1e5d7b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

T = "workspaces_workspaces"
INDEX = "ix_workspaces_workspaces_live_key"


def upgrade() -> None:
    ts = sa.DateTime(timezone=True)
    for col in (
        sa.Column("live_key", sa.String(64), nullable=True),
        sa.Column("os", sa.String(16), nullable=False, server_default="linux"),
        sa.Column("access", sa.String(8), nullable=False, server_default=""),
        sa.Column("agent_firewall", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("agent_firewall_reason", sa.String(300), nullable=False, server_default=""),
        sa.Column("create_attempted_at", ts, nullable=True),
        sa.Column("checked_at", ts, nullable=True),
        sa.Column("keys_changed_at", ts, nullable=True),
        sa.Column("end_proposal_id", sa.String(64), nullable=True),
    ):
        op.add_column(T, col)
    # The newest live workspace of each group holds the group's place; an older duplicate (it should not exist) keeps
    # running without one, so nothing is lost and no second one can be added.
    op.execute(sa.text(f"""
        UPDATE {T} SET live_key = group_id WHERE id IN (
            SELECT id FROM (
                SELECT id, ROW_NUMBER() OVER (PARTITION BY group_id ORDER BY created_at DESC, id DESC) AS n
                FROM {T} WHERE state NOT IN ('ended', 'detached')) newest
            WHERE n = 1)"""))
    op.create_index(INDEX, T, ["live_key"], unique=True)
    op.execute(sa.text(f"UPDATE {T} SET access = 'mesh', agent_firewall = false WHERE provider = 'own_server'"))
    op.execute(sa.text(f"""
        UPDATE {T} SET access = CASE WHEN EXISTS (
            SELECT 1 FROM workspaces_mesh_devices d WHERE d.workspace_id = {T}.id AND d.kind = 'server')
            THEN 'mesh' ELSE 'public' END
        WHERE provider <> 'own_server' AND instance_id IS NOT NULL"""))


def downgrade() -> None:
    # `ending` does not exist in the older code: hand those back as workspaces that can be ended again.
    op.execute(sa.text(f"UPDATE {T} SET state = 'failed' WHERE state = 'ending'"))
    op.drop_index(INDEX, table_name=T)
    for name in ("end_proposal_id", "keys_changed_at", "checked_at", "create_attempted_at", "agent_firewall_reason",
                 "agent_firewall", "access", "os", "live_key"):
        op.drop_column(T, name)
