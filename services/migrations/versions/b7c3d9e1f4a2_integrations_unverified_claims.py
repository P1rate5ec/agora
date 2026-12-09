"""Integrations: unverified flag on connections and works, author display name on connections.

Works imported through the self-service identity claim (pasted ORCID iD or picked OpenAlex author page, no ORCID
sign-in) are stored and shown as unverified. Existing rows default to false: the verified/unverified display for
them keeps coming from the ORCID sign-in comparison, as before.

Revision ID: b7c3d9e1f4a2
Revises: 9f4b2d7c1e85
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b7c3d9e1f4a2"
down_revision = "9f4b2d7c1e85"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("integrations_works", sa.Column("unverified", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("integrations_connections",
                  sa.Column("unverified", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("integrations_connections",
                  sa.Column("display_name", sa.String(length=200), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("integrations_connections", "display_name")
    op.drop_column("integrations_connections", "unverified")
    op.drop_column("integrations_works", "unverified")
