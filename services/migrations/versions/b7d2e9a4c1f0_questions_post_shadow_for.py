"""questions_posts.shadow_for: who a post must never reach (audit P2-2/P2-10). Expand-only.

Revision ID: b7d2e9a4c1f0
Revises: e5a1c9d3b7f2
Create Date: 2026-12-12 10:00:00
"""
from alembic import op
import sqlalchemy as sa
import agora.core.db


revision = 'b7d2e9a4c1f0'
down_revision = 'e5a1c9d3b7f2'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('questions_posts') as batch:
        batch.add_column(sa.Column('shadow_for', agora.core.db.JSONType(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('questions_posts') as batch:
        batch.drop_column('shadow_for')
