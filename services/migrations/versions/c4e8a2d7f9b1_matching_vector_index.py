"""matching: a vector index for the reverse view of both-direction scoring (mutual.py). Postgres with pgvector 0.7 or
newer only; elsewhere nothing happens. Expand-only: one index.

It is an index on an EXPRESSION, `vector::halfvec(<dim>)`, on purpose. An HNSW index gives approximate answers, and one
on the plain column would be picked up by every existing "nearest members" query and change what members see. Only a
query that spells out the same expression can use this one, and only mutual.py does, behind
`AGORA_MATCHING_VECTOR_INDEX=on`.

Cost at 20,000 members: about 15 s to build (writes to matching_fingerprints wait, reads do not) and 16 MB.

Revision ID: c4e8a2d7f9b1
Revises: b2d6f8a1c3e5
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c4e8a2d7f9b1"
down_revision = "b2d6f8a1c3e5"
branch_labels = None
depends_on = None

INDEX = "ix_matching_fingerprints_vector_hnsw"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    # The column is text when the database was set up without pgvector; its dimension comes from the table itself.
    dim = bind.execute(sa.text(
        "SELECT a.atttypmod FROM pg_attribute a WHERE a.attrelid = 'matching_fingerprints'::regclass "
        "AND a.attname = 'vector' AND a.atttypid = to_regtype('vector') AND to_regtype('halfvec') IS NOT NULL")).scalar()
    if dim is None or not 0 < dim <= 4000:
        return
    op.execute(f"CREATE INDEX IF NOT EXISTS {INDEX} ON matching_fingerprints "
               f"USING hnsw ((vector::halfvec({int(dim)})) halfvec_cosine_ops)")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f"DROP INDEX IF EXISTS {INDEX}")
