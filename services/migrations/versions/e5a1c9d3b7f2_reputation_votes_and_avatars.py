"""Reddit-style Radiants from votes (reputation_items, reputation_votes) and avatars (builder + picture)

Revision ID: e5a1c9d3b7f2
Revises: b7d2f4a6c8e1
Create Date: 2026-12-10 22:40:00
"""
from alembic import op
import sqlalchemy as sa
import agora.core.db


revision = 'e5a1c9d3b7f2'
down_revision = 'b7d2f4a6c8e1'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('reputation_items',
    sa.Column('source', sa.String(length=32), nullable=False),
    sa.Column('item_id', sa.String(length=200), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('author_id', sa.String(length=64), nullable=False),
    sa.Column('group_id', sa.String(length=64), nullable=True),
    sa.Column('anonymous', sa.Boolean(), nullable=False),
    sa.Column('removed', sa.Boolean(), nullable=False),
    sa.Column('net', sa.Integer(), nullable=False),
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('source', 'item_id', name='uq_reputation_items_source_item')
    )
    op.create_index(op.f('ix_reputation_items_author_id'), 'reputation_items', ['author_id'], unique=False)
    op.create_table('reputation_votes',
    sa.Column('item_ref', sa.String(length=64), nullable=False),
    sa.Column('voter_id', sa.String(length=64), nullable=False),
    sa.Column('author_id', sa.String(length=64), nullable=False),
    sa.Column('value', sa.Integer(), nullable=False),
    sa.Column('counted', sa.Boolean(), nullable=False),
    sa.Column('cast_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('item_ref', 'voter_id', name='uq_reputation_votes_item_voter')
    )
    op.create_index(op.f('ix_reputation_votes_item_ref'), 'reputation_votes', ['item_ref'], unique=False)
    op.create_index(op.f('ix_reputation_votes_voter_id'), 'reputation_votes', ['voter_id'], unique=False)
    op.create_index(op.f('ix_reputation_votes_author_id'), 'reputation_votes', ['author_id'], unique=False)
    op.create_index('ix_reputation_votes_pair', 'reputation_votes', ['voter_id', 'author_id'], unique=False)
    op.create_table('avatars_avatars',
    sa.Column('user_id', sa.String(length=64), nullable=False),
    sa.Column('mode', sa.String(length=16), nullable=False),
    sa.Column('spec', agora.core.db.JSONType(), nullable=False),
    sa.Column('photo', sa.LargeBinary(), nullable=True),
    sa.Column('photo_version', sa.Integer(), nullable=False),
    sa.Column('photo_removed', sa.Boolean(), nullable=False),
    sa.Column('photo_removed_reason', sa.String(length=300), nullable=False),
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_avatars_avatars_user_id'), 'avatars_avatars', ['user_id'], unique=True)


def downgrade() -> None:
    op.drop_index(op.f('ix_avatars_avatars_user_id'), table_name='avatars_avatars')
    op.drop_table('avatars_avatars')
    op.drop_index('ix_reputation_votes_pair', table_name='reputation_votes')
    op.drop_index(op.f('ix_reputation_votes_author_id'), table_name='reputation_votes')
    op.drop_index(op.f('ix_reputation_votes_voter_id'), table_name='reputation_votes')
    op.drop_index(op.f('ix_reputation_votes_item_ref'), table_name='reputation_votes')
    op.drop_table('reputation_votes')
    op.drop_index(op.f('ix_reputation_items_author_id'), table_name='reputation_items')
    op.drop_table('reputation_items')
