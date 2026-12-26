"""humanhand: sealed text, signature, versions and disputes

Revision ID: a7d3e9c1b5f2
Revises: f7b1c4d9e2a6
"""
import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "a7d3e9c1b5f2"
down_revision = "f7b1c4d9e2a6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("humanhand_records", sa.Column("previous_id", sa.String(length=64), nullable=True))
    op.add_column("humanhand_records", sa.Column("version", sa.Integer(), server_default="1", nullable=False))
    op.add_column("humanhand_records", sa.Column("canonical", sa.Text(), nullable=True))
    op.add_column("humanhand_records", sa.Column("openings", agora.core.db.JSONType(), nullable=True))
    op.add_column("humanhand_records", sa.Column("signature", sa.String(length=128), nullable=True))
    op.add_column("humanhand_records", sa.Column("public_key", sa.String(length=64), nullable=True))
    op.create_index(op.f("ix_humanhand_records_previous_id"), "humanhand_records", ["previous_id"])
    op.create_index(op.f("ix_humanhand_records_record_sha256"), "humanhand_records", ["record_sha256"])
    op.add_column("humanhand_entries", sa.Column("disputed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("humanhand_entries", sa.Column("dispute_note", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("humanhand_entries", "dispute_note")
    op.drop_column("humanhand_entries", "disputed_at")
    op.drop_index(op.f("ix_humanhand_records_record_sha256"), table_name="humanhand_records")
    op.drop_index(op.f("ix_humanhand_records_previous_id"), table_name="humanhand_records")
    for col in ("public_key", "signature", "openings", "canonical", "version", "previous_id"):
        op.drop_column("humanhand_records", col)
