"""byoagent: one grant per (member, app), client authentication, refresh successor, last use per agent

Duplicate grants for the same (owner, app) are merged first: the newest usable one stays, the others are removed and
their agent identities revoked (their tokens stop working because the grant they point to is gone).

Revision ID: c4d8b2f6a913
Revises: b8c1e5f7a2d4
Create Date: 2026-12-25 17:30:00
"""
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = 'c4d8b2f6a913'
down_revision = 'b8c1e5f7a2d4'
branch_labels = None
depends_on = None

UNIQUE = 'uq_byoagent_oauth_grants_owner_client'


def _merge_duplicates() -> None:
    conn = op.get_bind()
    g = sa.table('byoagent_oauth_grants', sa.column('id'), sa.column('owner_id'), sa.column('client_id'),
                 sa.column('agent_id'), sa.column('revoked_at', sa.DateTime(timezone=True)),
                 sa.column('created_at', sa.DateTime(timezone=True)))
    a = sa.table('byoagent_agents', sa.column('id'), sa.column('user_id'), sa.column('status'),
                 sa.column('revoked_at', sa.DateTime(timezone=True)))
    users = sa.table('users', sa.column('id'), sa.column('status'))
    kept: dict[tuple[str, str], str] = {}
    rows = conn.execute(sa.select(g).order_by(g.c.revoked_at.is_not(None), g.c.created_at.desc(), g.c.id)).all()
    for r in rows:
        key = (r.owner_id, r.client_id)
        if key not in kept:
            kept[key] = r.agent_id
            continue
        conn.execute(g.delete().where(g.c.id == r.id))
        if r.agent_id != kept[key]:
            user_id = conn.execute(sa.select(a.c.user_id).where(a.c.id == r.agent_id)).scalar()
            conn.execute(a.update().where(a.c.id == r.agent_id, a.c.status != 'revoked')
                         .values(status='revoked', revoked_at=datetime.now(UTC)))
            if user_id:
                conn.execute(users.update().where(users.c.id == user_id).values(status='deleted'))


def upgrade() -> None:
    op.add_column('byoagent_agents', sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('byoagent_oauth_clients', sa.Column('auth_methods', agora.core.db.JSONType(), nullable=True))
    op.add_column('byoagent_oauth_clients', sa.Column('jwks_uri', sa.String(length=500), nullable=True))
    op.add_column('byoagent_oauth_clients', sa.Column('jwks', agora.core.db.JSONType(), nullable=True))
    op.add_column('byoagent_oauth_clients', sa.Column('jwks_fetched_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('byoagent_oauth_refresh', sa.Column('replaced_by_id', sa.String(length=64), nullable=True))
    op.create_table('byoagent_oauth_assertions',
                    sa.Column('jti_hash', sa.String(length=64), nullable=False),
                    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
                    sa.Column('id', sa.String(length=64), nullable=False), sa.PrimaryKeyConstraint('id'))
    op.create_index(op.f('ix_byoagent_oauth_assertions_jti_hash'), 'byoagent_oauth_assertions', ['jti_hash'], unique=True)
    op.create_index(op.f('ix_byoagent_oauth_assertions_expires_at'), 'byoagent_oauth_assertions', ['expires_at'])
    _merge_duplicates()
    op.create_index(UNIQUE, 'byoagent_oauth_grants', ['owner_id', 'client_id'], unique=True)


def downgrade() -> None:
    op.drop_index(UNIQUE, table_name='byoagent_oauth_grants')
    op.drop_table('byoagent_oauth_assertions')
    op.drop_column('byoagent_oauth_refresh', 'replaced_by_id')
    for c in ('jwks_fetched_at', 'jwks', 'jwks_uri', 'auth_methods'):
        op.drop_column('byoagent_oauth_clients', c)
    op.drop_column('byoagent_agents', 'last_used_at')
