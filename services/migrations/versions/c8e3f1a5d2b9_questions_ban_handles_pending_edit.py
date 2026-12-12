"""Community ban handles (audit P2-3) and pending community edits (audit P2-8). Expand-only.

Revision ID: c8e3f1a5d2b9
Revises: b7d2e9a4c1f0
Create Date: 2026-12-12 11:00:00
"""
from alembic import op
import sqlalchemy as sa
import agora.core.db


revision = 'c8e3f1a5d2b9'
down_revision = 'b7d2e9a4c1f0'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('questions_community_ban_handles',
    sa.Column('slug', sa.String(length=40), nullable=False),
    sa.Column('user_id', sa.String(length=64), nullable=False),
    sa.Column('source_kind', sa.String(length=8), nullable=False),
    sa.Column('source_id', sa.String(length=64), nullable=False),
    sa.Column('reason', sa.String(length=300), nullable=False),
    sa.Column('banned_by', sa.String(length=64), nullable=True),
    sa.Column('from_anonymous', sa.Boolean(), nullable=False),
    sa.Column('inert', sa.Boolean(), nullable=False),
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_questions_community_ban_handles_slug'), 'questions_community_ban_handles', ['slug'], unique=False)
    op.create_index(op.f('ix_questions_community_ban_handles_user_id'), 'questions_community_ban_handles', ['user_id'], unique=False)
    with op.batch_alter_table('questions_communities') as batch:
        batch.add_column(sa.Column('pending_edit', agora.core.db.JSONType(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('questions_communities') as batch:
        batch.drop_column('pending_edit')
    op.drop_index(op.f('ix_questions_community_ban_handles_user_id'), table_name='questions_community_ban_handles')
    op.drop_index(op.f('ix_questions_community_ban_handles_slug'), table_name='questions_community_ban_handles')
    op.drop_table('questions_community_ban_handles')
