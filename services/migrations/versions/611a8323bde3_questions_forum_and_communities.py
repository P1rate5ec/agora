"""questions: open-questions forum (Reddit-style) and communities with admins and staff approval

Revision ID: 611a8323bde3
Revises: b7d2f4a6c8e1
Create Date: 2026-12-10 22:29:49.563283
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

import agora.core.db


revision = '611a8323bde3'
down_revision = 'b7d2f4a6c8e1'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('questions_communities',
    sa.Column('slug', sa.String(length=40), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('description', sa.String(length=500), nullable=False),
    sa.Column('rules', sa.Text(), nullable=False),
    sa.Column('fields', agora.core.db.JSONType(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('created_by', sa.String(length=64), nullable=True),
    sa.Column('reviewed_by', sa.String(length=64), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('review_note', sa.String(length=500), nullable=False),
    sa.Column('member_count', sa.Integer(), nullable=False),
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_questions_communities_created_by'), 'questions_communities', ['created_by'], unique=False)
    op.create_index(op.f('ix_questions_communities_slug'), 'questions_communities', ['slug'], unique=True)
    op.create_index(op.f('ix_questions_communities_status'), 'questions_communities', ['status'], unique=False)
    op.create_table('questions_community_bans',
    sa.Column('slug', sa.String(length=40), nullable=False),
    sa.Column('user_id', sa.String(length=64), nullable=False),
    sa.Column('reason', sa.String(length=300), nullable=False),
    sa.Column('banned_by', sa.String(length=64), nullable=True),
    sa.Column('from_anonymous', sa.Boolean(), nullable=False),
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('slug', 'user_id', name='uq_questions_community_ban')
    )
    op.create_index(op.f('ix_questions_community_bans_slug'), 'questions_community_bans', ['slug'], unique=False)
    op.create_index(op.f('ix_questions_community_bans_user_id'), 'questions_community_bans', ['user_id'], unique=False)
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
    op.create_table('questions_community_roles',
    sa.Column('slug', sa.String(length=40), nullable=False),
    sa.Column('user_id', sa.String(length=64), nullable=False),
    sa.Column('role', sa.String(length=8), nullable=False),
    sa.Column('added_by', sa.String(length=64), nullable=True),
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('slug', 'user_id', name='uq_questions_community_role')
    )
    op.create_index(op.f('ix_questions_community_roles_slug'), 'questions_community_roles', ['slug'], unique=False)
    op.create_index(op.f('ix_questions_community_roles_user_id'), 'questions_community_roles', ['user_id'], unique=False)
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
    sa.Column('removed_by', sa.String(length=16), nullable=False),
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
    sa.Column('community', sa.String(length=64), nullable=True),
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
    sa.Column('removed_by', sa.String(length=16), nullable=False),
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_questions_questions_audience'), 'questions_questions', ['audience'], unique=False)
    op.create_index(op.f('ix_questions_questions_author_id'), 'questions_questions', ['author_id'], unique=False)
    op.create_index(op.f('ix_questions_questions_community'), 'questions_questions', ['community'], unique=False)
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
    op.drop_index(op.f('ix_questions_questions_community'), table_name='questions_questions')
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
    op.drop_index(op.f('ix_questions_community_roles_user_id'), table_name='questions_community_roles')
    op.drop_index(op.f('ix_questions_community_roles_slug'), table_name='questions_community_roles')
    op.drop_table('questions_community_roles')
    op.drop_index(op.f('ix_questions_community_joins_user_id'), table_name='questions_community_joins')
    op.drop_index(op.f('ix_questions_community_joins_slug'), table_name='questions_community_joins')
    op.drop_table('questions_community_joins')
    op.drop_index(op.f('ix_questions_community_bans_user_id'), table_name='questions_community_bans')
    op.drop_index(op.f('ix_questions_community_bans_slug'), table_name='questions_community_bans')
    op.drop_table('questions_community_bans')
    op.drop_index(op.f('ix_questions_communities_status'), table_name='questions_communities')
    op.drop_index(op.f('ix_questions_communities_slug'), table_name='questions_communities')
    op.drop_index(op.f('ix_questions_communities_created_by'), table_name='questions_communities')
    op.drop_table('questions_communities')
