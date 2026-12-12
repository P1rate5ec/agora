"""avatars_avatars.photo_visibility (audit P2-7). Expand-only; NULL means the default level.

Revision ID: d4a6b8c0e2f1
Revises: c8e3f1a5d2b9
Create Date: 2026-12-12 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = 'd4a6b8c0e2f1'
down_revision = 'c8e3f1a5d2b9'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('avatars_avatars') as batch:
        batch.add_column(sa.Column('photo_visibility', sa.String(length=16), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('avatars_avatars') as batch:
        batch.drop_column('photo_visibility')
