"""questions forum tables (open-questions forum, Reddit-style: votes, hot rank, communities)

Revision ID: d13787a41de6
Revises: b7d2f4a6c8e1
Create Date: 2026-12-10 21:44:44.854631
"""
from alembic import op
import sqlalchemy as sa
import agora.core.db


revision = 'd13787a41de6'
down_revision = 'b7d2f4a6c8e1'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('questions_community_joins',
    sa.Column('slug', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.String(length=64), nullable=False),
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('slug', 'user_id', name='uq_questions_community_join')
    )
    op.create_index(op.f('ix_questions_community_joins_slug'), 'questions_community_joins', ['slug'], unique=False)
    op.create_index(op.f('ix_questions_community_joins_user_id'), 'questions_community_joins', ['user_id'], unique=False)
    op.create_table('questions_follows',
    sa.Column('question_id', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.String(length=64), nullable=False),
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('question_id', 'user_id', name='uq_questions_follow')
    )
    op.create_index(op.f('ix_questions_follows_question_id'), 'questions_follows', ['question_id'], unique=False)
    op.create_index(op.f('ix_questions_follows_user_id'), 'questions_follows', ['user_id'], unique=False)
    op.create_table('questions_posts',
    sa.Column('question_id', sa.String(length=64), nullable=False),
    sa.Column('author_id', sa.String(length=64), nullable=True),
    sa.Column('kind', sa.String(length=8), nullable=False),
    sa.Column('parent_id', sa.String(length=64), nullable=True),
    sa.Column('depth', sa.Integer(), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('anonymous', sa.Boolean(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('score', sa.Integer(), nullable=False),
    sa.Column('ups', sa.Integer(), nullable=False),
    sa.Column('downs', sa.Integer(), nullable=False),
    sa.Column('edited_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('removed_reason', sa.String(length=200), nullable=False),
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_questions_posts_author_id'), 'questions_posts', ['author_id'], unique=False)
    op.create_index(op.f('ix_questions_posts_parent_id'), 'questions_posts', ['parent_id'], unique=False)
    op.create_index(op.f('ix_questions_posts_question_id'), 'questions_posts', ['question_id'], unique=False)
    op.create_index(op.f('ix_questions_posts_status'), 'questions_posts', ['status'], unique=False)
    op.create_table('questions_questions',
    sa.Column('author_id', sa.String(length=64), nullable=True),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('fields', agora.core.db.JSONType(), nullable=False),
    sa.Column('tags', agora.core.db.JSONType(), nullable=False),
    sa.Column('audience', sa.String(length=16), nullable=False),
    sa.Column('group_id', sa.String(length=64), nullable=True),
    sa.Column('anonymous', sa.Boolean(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('accepted_post_id', sa.String(length=64), nullable=True),
    sa.Column('answer_count', sa.Integer(), nullable=False),
    sa.Column('score', sa.Integer(), nullable=False),
    sa.Column('ups', sa.Integer(), nullable=False),
    sa.Column('downs', sa.Integer(), nullable=False),
    sa.Column('hot', sa.Float(), nullable=False),
    sa.Column('last_activity_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('edited_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('removed_reason', sa.String(length=200), nullable=False),
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_questions_questions_audience'), 'questions_questions', ['audience'], unique=False)
    op.create_index(op.f('ix_questions_questions_author_id'), 'questions_questions', ['author_id'], unique=False)
    op.create_index(op.f('ix_questions_questions_group_id'), 'questions_questions', ['group_id'], unique=False)
    op.create_index(op.f('ix_questions_questions_hot'), 'questions_questions', ['hot'], unique=False)
    op.create_index(op.f('ix_questions_questions_last_activity_at'), 'questions_questions', ['last_activity_at'], unique=False)
    op.create_index(op.f('ix_questions_questions_score'), 'questions_questions', ['score'], unique=False)
    op.create_index(op.f('ix_questions_questions_status'), 'questions_questions', ['status'], unique=False)
    op.create_table('questions_votes',
    sa.Column('target_kind', sa.String(length=8), nullable=False),
    sa.Column('target_id', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.String(length=64), nullable=False),
    sa.Column('value', sa.Integer(), nullable=False),
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('target_id', 'user_id', name='uq_questions_vote')
    )
    op.create_index(op.f('ix_questions_votes_target_id'), 'questions_votes', ['target_id'], unique=False)
    op.create_index(op.f('ix_questions_votes_user_id'), 'questions_votes', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_questions_votes_user_id'), table_name='questions_votes')
    op.drop_index(op.f('ix_questions_votes_target_id'), table_name='questions_votes')
    op.drop_table('questions_votes')
    op.drop_index(op.f('ix_questions_questions_status'), table_name='questions_questions')
    op.drop_index(op.f('ix_questions_questions_score'), table_name='questions_questions')
    op.drop_index(op.f('ix_questions_questions_last_activity_at'), table_name='questions_questions')
    op.drop_index(op.f('ix_questions_questions_hot'), table_name='questions_questions')
    op.drop_index(op.f('ix_questions_questions_group_id'), table_name='questions_questions')
    op.drop_index(op.f('ix_questions_questions_author_id'), table_name='questions_questions')
    op.drop_index(op.f('ix_questions_questions_audience'), table_name='questions_questions')
    op.drop_table('questions_questions')
    op.drop_index(op.f('ix_questions_posts_status'), table_name='questions_posts')
    op.drop_index(op.f('ix_questions_posts_question_id'), table_name='questions_posts')
    op.drop_index(op.f('ix_questions_posts_parent_id'), table_name='questions_posts')
    op.drop_index(op.f('ix_questions_posts_author_id'), table_name='questions_posts')
    op.drop_table('questions_posts')
    op.drop_index(op.f('ix_questions_follows_user_id'), table_name='questions_follows')
    op.drop_index(op.f('ix_questions_follows_question_id'), table_name='questions_follows')
    op.drop_table('questions_follows')
    op.drop_index(op.f('ix_questions_community_joins_user_id'), table_name='questions_community_joins')
    op.drop_index(op.f('ix_questions_community_joins_slug'), table_name='questions_community_joins')
    op.drop_table('questions_community_joins')
