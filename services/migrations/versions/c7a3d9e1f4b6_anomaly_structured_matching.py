"""anomaly: structured entries (quantity, label, choices, signature), two-step consent on matches. Expand-only.

Revision ID: c7a3d9e1f4b6
Revises: c4a7d2e9f1b6
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "c7a3d9e1f4b6"
down_revision = "c4a7d2e9f1b6"
branch_labels = None
depends_on = None


ENTRY_COLUMNS = ("label", "quantity", "other_names", "signature", "seek_match", "compare_meaning", "embedder", "match_after")
MATCH_COLUMNS = ("same", "names_a", "names_b", "expires_at")


def upgrade() -> None:
    with op.batch_alter_table("anomaly_entries") as b:
        b.add_column(sa.Column("label", sa.String(length=120), nullable=True))
        b.add_column(sa.Column("quantity", sa.String(length=300), nullable=True))
        b.add_column(sa.Column("other_names", sa.String(length=300), nullable=True))
        b.add_column(sa.Column("signature", agora.core.db.JSONType(), nullable=True))
        b.add_column(sa.Column("seek_match", sa.Boolean(), server_default=sa.true(), nullable=False))
        b.add_column(sa.Column("compare_meaning", sa.Boolean(), server_default=sa.false(), nullable=False))
        b.add_column(sa.Column("embedder", sa.String(length=160), nullable=True))
        b.add_column(sa.Column("match_after", sa.DateTime(timezone=True), nullable=True))
    # Embeddings made before the member could choose are dropped: from now on they are opt-in.
    op.execute("UPDATE anomaly_entries SET vector = NULL")
    # One row per pair from now on: of any double keep an introduction first, then the oldest.
    op.execute("""DELETE FROM anomaly_matches WHERE id IN (SELECT id FROM (SELECT id, row_number() OVER (
        PARTITION BY entry_a, entry_b ORDER BY CASE status WHEN 'introduced' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END,
        created_at, id) AS n FROM anomaly_matches) d WHERE n > 1)""")
    with op.batch_alter_table("anomaly_matches") as b:
        b.add_column(sa.Column("same", agora.core.db.JSONType(), server_default=sa.text("'[]'"), nullable=False))
        b.add_column(sa.Column("names_a", sa.Boolean(), server_default=sa.false(), nullable=False))
        b.add_column(sa.Column("names_b", sa.Boolean(), server_default=sa.false(), nullable=False))
        b.add_column(sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
        b.create_unique_constraint("uq_anomaly_match_pair", ["entry_a", "entry_b"])


def downgrade() -> None:
    with op.batch_alter_table("anomaly_matches") as b:
        b.drop_constraint("uq_anomaly_match_pair", type_="unique")
        for col in MATCH_COLUMNS:
            b.drop_column(col)
    with op.batch_alter_table("anomaly_entries") as b:
        for col in ENTRY_COLUMNS:
            b.drop_column(col)
