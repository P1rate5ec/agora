"""matching: co-author index (matching_coauthor_keys) and weekly exposure counts (matching_exposure,
matching_exposure_counted). Expand-only: three new tables. The index is filled from the existing fingerprints so
`AGORA_MATCHING_COAUTHOR_INDEX=on` can be switched on right after the migration.

Revision ID: a4c8e2f6b0d3
Revises: f9d1b3e5a7c2
"""
from __future__ import annotations

import json
import uuid

import sqlalchemy as sa
from alembic import op

revision = "a4c8e2f6b0d3"
down_revision = "f9d1b3e5a7c2"
branch_labels = None
depends_on = None

PREFIXES = ("https://orcid.org/", "http://orcid.org/", "https://openalex.org/", "http://openalex.org/")


def _norm(key: str) -> str:
    """Same as agora.modules.matching.fingerprint._key (copied: a migration must not import application code)."""
    s = str(key).strip()
    for prefix in PREFIXES:
        if s.lower().startswith(prefix):
            s = s[len(prefix):]
    return s.lower()


def upgrade() -> None:
    keys = op.create_table(
        "matching_coauthor_keys",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("key", sa.String(length=200), nullable=False),
        sa.Column("norm", sa.String(length=200), nullable=False),
        sa.UniqueConstraint("user_id", "key", name="uq_matching_coauthor_keys_pair"),
    )
    op.create_index("ix_matching_coauthor_keys_user_id", "matching_coauthor_keys", ["user_id"])
    op.create_index("ix_matching_coauthor_keys_key", "matching_coauthor_keys", ["key"])
    op.create_index("ix_matching_coauthor_keys_norm", "matching_coauthor_keys", ["norm"])
    op.create_table(
        "matching_exposure",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("week", sa.String(length=16), nullable=False),
        sa.Column("shown", sa.Integer(), server_default="0", nullable=False),
        sa.UniqueConstraint("user_id", "week", name="uq_matching_exposure_user_week"),
    )
    op.create_index("ix_matching_exposure_user_id", "matching_exposure", ["user_id"])
    op.create_index("ix_matching_exposure_week", "matching_exposure", ["week"])
    op.create_table(
        "matching_exposure_counted",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("week", sa.String(length=16), nullable=False),
    )
    op.create_index("ix_matching_exposure_counted_user_id", "matching_exposure_counted", ["user_id"], unique=True)

    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT user_id, coauthors FROM matching_fingerprints")).fetchall()
    batch: list[dict] = []
    for user_id, coauthors in rows:
        if isinstance(coauthors, str):
            try:
                coauthors = json.loads(coauthors)
            except ValueError:
                coauthors = []
        for key in sorted({str(k)[:200] for k in coauthors or [] if str(k).strip()}):
            batch.append({"id": uuid.uuid4().hex, "user_id": user_id, "key": key, "norm": _norm(key)[:200]})
        if len(batch) >= 1000:
            op.bulk_insert(keys, batch)
            batch = []
    if batch:
        op.bulk_insert(keys, batch)


def downgrade() -> None:
    op.drop_table("matching_exposure_counted")
    op.drop_table("matching_exposure")
    op.drop_table("matching_coauthor_keys")
