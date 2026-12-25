"""securemsg: proven device keys, key history, small groups, message ids

The feature has never been switched on, so nothing readable is lost: queued items in the old format are dropped, and
devices registered without a proof of their key are marked removed (their owners set up again).

Revision ID: d7a4c2e9b613
Revises: b8c1e5f7a2d4
Create Date: 2026-12-25 17:30:00
"""
import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "d7a4c2e9b613"
down_revision = "b8c1e5f7a2d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM securemsg_deliveries")
    op.execute("DELETE FROM securemsg_messages")
    with op.batch_alter_table("securemsg_devices") as t:
        t.add_column(sa.Column("state", sa.String(length=12), server_default="revoked", nullable=False))
        t.add_column(sa.Column("fingerprint", sa.String(length=64), server_default="", nullable=False))
        t.add_column(sa.Column("name", sa.String(length=40), server_default="", nullable=False))
        t.add_column(sa.Column("approved_by", sa.String(length=64), nullable=True))
        t.add_column(sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True))
        t.add_column(sa.Column("recovery_ready_at", sa.DateTime(timezone=True), nullable=True))
        t.add_column(sa.Column("last_used", sa.Date(), nullable=True))
    op.create_index(op.f("ix_securemsg_devices_fingerprint"), "securemsg_devices", ["fingerprint"], unique=False)
    op.execute("UPDATE securemsg_devices SET revoked_at = CURRENT_TIMESTAMP WHERE revoked_at IS NULL")
    with op.batch_alter_table("securemsg_messages") as t:
        t.add_column(sa.Column("msg_id", sa.String(length=66), nullable=False))
        t.add_column(sa.Column("sender_device_id", sa.String(length=64), nullable=False))
        t.add_column(sa.Column("size", sa.Integer(), nullable=False))
        t.create_unique_constraint("uq_securemsg_messages_sender_msg", ["sender_user_id", "msg_id"])
    op.create_index(op.f("ix_securemsg_messages_sender_device_id"), "securemsg_messages", ["sender_device_id"], unique=False)

    op.create_table(
        "securemsg_key_owners",
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("retired", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("fingerprint"),
    )
    op.create_index(op.f("ix_securemsg_key_owners_user_id"), "securemsg_key_owners", ["user_id"], unique=False)
    op.create_table(
        "securemsg_challenges",
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("purpose", sa.String(length=12), nullable=False),
        sa.Column("nonce", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_securemsg_challenges_user_id"), "securemsg_challenges", ["user_id"], unique=False)
    op.create_index(op.f("ix_securemsg_challenges_expires_at"), "securemsg_challenges", ["expires_at"], unique=False)
    op.create_table(
        "securemsg_key_events",
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("entry", agora.core.db.JSONType(), nullable=False),
        sa.Column("hash", sa.String(length=64), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "seq", name="uq_securemsg_key_events_user_seq"),
    )
    op.create_index(op.f("ix_securemsg_key_events_user_id"), "securemsg_key_events", ["user_id"], unique=False)
    op.create_table(
        "securemsg_groups",
        sa.Column("conv_id", sa.String(length=64), nullable=False),
        sa.Column("owner_user_id", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("conv_id"),
    )
    op.create_index(op.f("ix_securemsg_groups_owner_user_id"), "securemsg_groups", ["owner_user_id"], unique=False)
    op.create_table(
        "securemsg_group_members",
        sa.Column("conv_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("state", sa.String(length=12), nullable=False),
        sa.Column("invited_by", sa.String(length=64), nullable=True),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("conv_id", "user_id", name="uq_securemsg_group_members_conv_user"),
    )
    op.create_index(op.f("ix_securemsg_group_members_conv_id"), "securemsg_group_members", ["conv_id"], unique=False)
    op.create_index(op.f("ix_securemsg_group_members_user_id"), "securemsg_group_members", ["user_id"], unique=False)


def downgrade() -> None:
    op.execute("DELETE FROM securemsg_deliveries")
    op.execute("DELETE FROM securemsg_messages")
    for table in ("group_members", "groups", "key_events", "challenges", "key_owners"):
        op.drop_table(f"securemsg_{table}")
    op.drop_index(op.f("ix_securemsg_messages_sender_device_id"), table_name="securemsg_messages")
    with op.batch_alter_table("securemsg_messages") as t:
        t.drop_constraint("uq_securemsg_messages_sender_msg", type_="unique")
        for col in ("size", "sender_device_id", "msg_id"):
            t.drop_column(col)
    op.drop_index(op.f("ix_securemsg_devices_fingerprint"), table_name="securemsg_devices")
    with op.batch_alter_table("securemsg_devices") as t:
        for col in ("last_used", "recovery_ready_at", "activated_at", "approved_by", "name", "fingerprint", "state"):
            t.drop_column(col)
