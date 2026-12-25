"""neutralground: both groups approve a program, invited person, shared file names, declined exports. Expand-only.

Existing sessions keep working as they were opened: they are marked `managed`, so the module that opened one (Score)
may still start its agreed job; members' own runs need both groups' approval from now on. Exports of files a program
wrote get their run id, so their names and hashes are hidden until both groups signed.

Revision ID: c3a8f1e5d7b2
Revises: b8c1e5f7a2d4
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "c3a8f1e5d7b2"
down_revision = "b8c1e5f7a2d4"
branch_labels = None
depends_on = None

INDEXES = {"neutralground_sessions": "invited_user_id", "neutralground_audit": "actor_id"}


def _columns() -> dict[str, list[sa.Column]]:
    return {
        "neutralground_sessions": [
            sa.Column("invited_user_id", sa.String(length=64), nullable=True),
            sa.Column("run_approval", sa.Boolean(), server_default=sa.true(), nullable=False),
            sa.Column("managed", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("expiry_warned_at", sa.DateTime(timezone=True), nullable=True),
        ],
        "neutralground_manifest_items": [
            sa.Column("size", sa.BigInteger(), nullable=True),
            sa.Column("staged_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("name_shared", sa.Boolean(), server_default=sa.false(), nullable=False),
        ],
        "neutralground_exports": [sa.Column("run_id", sa.String(length=64), nullable=True)],
        "neutralground_audit": [sa.Column("group_id", sa.String(length=64), nullable=True)],
        "neutralground_runs": [
            sa.Column("program", sa.Text(), nullable=True),
            sa.Column("timeout_s", sa.Integer(), nullable=True),
            sa.Column("output_files", agora.core.db.JSONType(), nullable=True),
            sa.Column("approvals", agora.core.db.JSONType(), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        ],
    }


def upgrade() -> None:
    for table, columns in _columns().items():
        for column in columns:
            op.add_column(table, column)
    for table, column in INDEXES.items():
        op.create_index(f"ix_{table}_{column}", table, [column], unique=False)
    op.execute(sa.text("UPDATE neutralground_sessions SET managed = true"))
    # run_job named these "run-<run id>/<file>"
    exports = sa.table("neutralground_exports", sa.column("id", sa.String), sa.column("artifact_name", sa.String),
                       sa.column("run_id", sa.String))
    bind = op.get_bind()
    for eid, name in bind.execute(sa.select(exports.c.id, exports.c.artifact_name).where(
            exports.c.artifact_name.like("run-%/%"))).all():
        bind.execute(exports.update().where(exports.c.id == eid).values(run_id=name[4:].split("/", 1)[0][:64]))


def downgrade() -> None:
    for table, column in INDEXES.items():
        op.drop_index(f"ix_{table}_{column}", table_name=table)
    for table, columns in _columns().items():
        for column in reversed(columns):
            op.drop_column(table, column.name)
