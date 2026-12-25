"""ifwevanish: split keys, release agents as rows, hand-overs, the watcher's notes, group deposits.

Existing deposits keep working as "server" (Agora holds the key). The release agents move from a JSON list on the
deposit to their own table; downgrade puts them back (split keys cannot be kept by the old version and are lost).

Revision ID: c5e9a1d7b3f8
Revises: b8c1e5f7a2d4
"""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "c5e9a1d7b3f8"
down_revision = "b8c1e5f7a2d4"
branch_labels = None
depends_on = None

J = agora.core.db.JSONType
D = "ifwevanish_deposits"
TS = sa.DateTime(timezone=True)


def _dedupe(table: str, other: str) -> None:
    """Keep the newest row of each (deposit_id, other) pair, so the unique constraint can be added."""
    op.execute(f"""DELETE FROM {table} WHERE id IN (SELECT id FROM (SELECT id, row_number() OVER (
        PARTITION BY deposit_id, {other} ORDER BY created_at DESC, id DESC) AS n FROM {table}) t WHERE n > 1)""")


def upgrade() -> None:
    op.create_table(
        "ifwevanish_agents",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("deposit_id", sa.String(64), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("accepted", sa.Boolean(), nullable=False),
        sa.Column("envelope", J(), nullable=True),
        sa.Column("key_fingerprint", sa.String(64), nullable=False),
        sa.Column("approved_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.UniqueConstraint("deposit_id", "user_id", name="uq_ifwevanish_agent"),
    )
    op.create_index("ix_ifwevanish_agents_deposit_id", "ifwevanish_agents", ["deposit_id"])
    op.create_index("ix_ifwevanish_agents_user_id", "ifwevanish_agents", ["user_id"])
    op.create_table(
        "ifwevanish_handovers",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("deposit_id", sa.String(64), nullable=False),
        sa.Column("agent_id", sa.String(64), nullable=False),
        sa.Column("recipient_id", sa.String(64), nullable=False),
        sa.Column("envelope", J(), nullable=False),
        sa.Column("key_fingerprint", sa.String(64), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.UniqueConstraint("deposit_id", "agent_id", "recipient_id", name="uq_ifwevanish_handover"),
    )
    for col in ("deposit_id", "agent_id", "recipient_id"):
        op.create_index(f"ix_ifwevanish_handovers_{col}", "ifwevanish_handovers", [col])

    bind = op.get_bind()
    agents = sa.table("ifwevanish_agents", *(sa.column(c) for c in ("id", "deposit_id", "user_id", "key_fingerprint")),
                      sa.column("accepted", sa.Boolean()), sa.column("created_at", TS), sa.column("updated_at", TS))
    now = datetime.now(UTC)
    for row in bind.execute(sa.text(f"SELECT id, release_agents FROM {D}")).all():
        raw = row.release_agents
        ids = json.loads(raw) if isinstance(raw, str) else (raw or [])
        for i, uid in enumerate(dict.fromkeys(ids)):
            at = now + timedelta(microseconds=i)  # keeps their order
            bind.execute(agents.insert().values(id=uuid.uuid4().hex, deposit_id=row.id, user_id=uid, accepted=True,
                                                key_fingerprint="", created_at=at, updated_at=at))
    _dedupe("ifwevanish_beneficiaries", "user_id")
    _dedupe("ifwevanish_versions", "version")
    with op.batch_alter_table("ifwevanish_beneficiaries") as b:
        b.create_unique_constraint("uq_ifwevanish_beneficiary", ["deposit_id", "user_id"])
    with op.batch_alter_table("ifwevanish_versions") as b:
        b.create_unique_constraint("uq_ifwevanish_version", ["deposit_id", "version"])
    with op.batch_alter_table(D) as b:
        b.drop_column("release_agents")
        b.add_column(sa.Column("group_id", sa.String(64), nullable=True))
        b.add_column(sa.Column("client_ref", sa.String(64), nullable=True))
        b.add_column(sa.Column("ciphertext", sa.Text(), nullable=True))
        b.add_column(sa.Column("mode", sa.String(16), nullable=False, server_default="server"))
        b.add_column(sa.Column("share_ref", sa.String(64), nullable=False, server_default=""))
        b.add_column(sa.Column("owner_envelope", J(), nullable=True))
        b.add_column(sa.Column("cancel_at", TS, nullable=True))
        b.add_column(sa.Column("warned_at", TS, nullable=True))
        b.add_column(sa.Column("notices", J(), nullable=False, server_default="[]"))
        b.add_column(sa.Column("last_checked_at", TS, nullable=True))
        b.add_column(sa.Column("hold_until", TS, nullable=True))
        b.add_column(sa.Column("health", sa.String(16), nullable=False, server_default="ok"))
        b.create_unique_constraint("uq_ifwevanish_deposit_client_ref", ["company_id", "client_ref"])
        b.create_index("ix_ifwevanish_deposits_group_id", ["group_id"])


def downgrade() -> None:
    bind = op.get_bind()
    named: dict[str, list[str]] = {}
    for row in bind.execute(sa.text("SELECT deposit_id, user_id FROM ifwevanish_agents ORDER BY created_at, id")).all():
        named.setdefault(row.deposit_id, []).append(row.user_id)
    with op.batch_alter_table(D) as b:
        b.drop_index("ix_ifwevanish_deposits_group_id")
        b.drop_constraint("uq_ifwevanish_deposit_client_ref", type_="unique")
        for col in ("health", "hold_until", "last_checked_at", "notices", "warned_at", "cancel_at", "owner_envelope",
                    "share_ref", "mode", "ciphertext", "client_ref", "group_id"):
            b.drop_column(col)
        b.add_column(sa.Column("release_agents", J(), nullable=False, server_default="[]"))
    deposits = sa.table(D, sa.column("id"), sa.column("release_agents", J()))
    for deposit_id, ids in named.items():
        bind.execute(deposits.update().where(deposits.c.id == deposit_id).values(release_agents=ids))
    with op.batch_alter_table(D) as b:
        b.alter_column("release_agents", server_default=None)
    with op.batch_alter_table("ifwevanish_versions") as b:
        b.drop_constraint("uq_ifwevanish_version", type_="unique")
    with op.batch_alter_table("ifwevanish_beneficiaries") as b:
        b.drop_constraint("uq_ifwevanish_beneficiary", type_="unique")
    op.drop_table("ifwevanish_handovers")
    op.drop_table("ifwevanish_agents")
