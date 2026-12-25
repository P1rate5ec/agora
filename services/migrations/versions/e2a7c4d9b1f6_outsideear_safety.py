"""outsideear: one conversation per question, delayed offers, retention dates, reports, removals

Revision ID: e2a7c4d9b1f6
Revises: b8c1e5f7a2d4
Create Date: 2026-12-25 12:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = 'e2a7c4d9b1f6'
down_revision = 'b8c1e5f7a2d4'
branch_labels = None
depends_on = None

WHEN = sa.DateTime(timezone=True)
SIDES = [f"{role}_{what}" for role in ("requester", "adviser") for what in ("nudge_at", "told_at", "read_at")]


def _base() -> list:
    return [sa.Column('id', sa.String(length=64), nullable=False), sa.Column('created_at', WHEN, nullable=False),
            sa.Column('updated_at', WHEN, nullable=False), sa.PrimaryKeyConstraint('id')]


def upgrade() -> None:
    with op.batch_alter_table('outsideear_advisers') as t:
        t.add_column(sa.Column('used_month', sa.String(length=7), server_default='', nullable=False))
        t.add_column(sa.Column('used_count', sa.Integer(), server_default='0', nullable=False))
    with op.batch_alter_table('outsideear_requests') as t:
        t.add_column(sa.Column('verified_only', sa.Boolean(), server_default=sa.true(), nullable=False))
        t.add_column(sa.Column('use_pen_name', sa.Boolean(), server_default=sa.false(), nullable=False))
        t.add_column(sa.Column('search_until', WHEN, nullable=True))
        t.add_column(sa.Column('closed_at', WHEN, nullable=True))
        t.create_index('ix_outsideear_requests_status', ['status'])
    # Earlier questions get an end too, so the retention rule reaches them.
    op.execute("UPDATE outsideear_requests SET search_until = updated_at, "
               "closed_at = CASE WHEN status = 'closed' THEN updated_at END")
    # Repeats: keep one offer per adviser and question, and one conversation per question.
    op.execute("DELETE FROM outsideear_offers WHERE id NOT IN "
               "(SELECT MIN(id) FROM outsideear_offers GROUP BY request_id, adviser_id)")
    op.execute("UPDATE outsideear_conversations SET request_id = 'dup:' || id WHERE id NOT IN "
               "(SELECT MIN(id) FROM outsideear_conversations GROUP BY request_id)")
    with op.batch_alter_table('outsideear_offers') as t:
        t.add_column(sa.Column('visible_at', WHEN, nullable=True))
        t.add_column(sa.Column('expires_at', WHEN, nullable=True))
        t.add_column(sa.Column('told', sa.Boolean(), server_default=sa.false(), nullable=False))
        t.create_unique_constraint('uq_outsideear_offer', ['request_id', 'adviser_id'])
    op.drop_index('ix_outsideear_conversations_request_id', table_name='outsideear_conversations')
    op.create_index('ix_outsideear_conversations_request_id', 'outsideear_conversations', ['request_id'], unique=True)
    with op.batch_alter_table('outsideear_conversations') as t:
        for name in ('closed_at', 'end_after', *SIDES):
            t.add_column(sa.Column(name, WHEN, nullable=True))
    with op.batch_alter_table('outsideear_thanks') as t:
        t.add_column(sa.Column('profile_state', sa.String(length=16), server_default='none', nullable=False))
    op.create_table('outsideear_avoid', sa.Column('pair_tag', sa.String(length=64), nullable=False), *_base())
    op.create_index('ix_outsideear_avoid_pair_tag', 'outsideear_avoid', ['pair_tag'], unique=True)
    op.create_table('outsideear_bars', sa.Column('user_id', sa.String(length=64), nullable=False),
                    sa.Column('report_id', sa.String(length=64), nullable=False), *_base())
    op.create_index('ix_outsideear_bars_user_id', 'outsideear_bars', ['user_id'], unique=True)
    op.create_index('ix_outsideear_bars_report_id', 'outsideear_bars', ['report_id'])
    op.create_table('outsideear_reports',
                    sa.Column('conversation_id', sa.String(length=64), nullable=False),
                    sa.Column('reported_role', sa.String(length=16), nullable=False),
                    sa.Column('reported_user_enc', sa.Text(), nullable=False),
                    sa.Column('reason', sa.String(length=32), nullable=False),
                    sa.Column('note_enc', sa.Text(), nullable=False),
                    sa.Column('evidence_enc', sa.Text(), nullable=True),
                    sa.Column('status', sa.String(length=16), nullable=False),
                    sa.Column('resolution', sa.String(length=16), server_default='', nullable=False),
                    sa.Column('resolved_at', WHEN, nullable=True), *_base(),
                    sa.UniqueConstraint('conversation_id', 'reported_role', name='uq_outsideear_report'))
    op.create_index('ix_outsideear_reports_conversation_id', 'outsideear_reports', ['conversation_id'])
    op.create_index('ix_outsideear_reports_status', 'outsideear_reports', ['status'])


def downgrade() -> None:
    for table in ('outsideear_reports', 'outsideear_bars', 'outsideear_avoid'):
        op.drop_table(table)
    with op.batch_alter_table('outsideear_thanks') as t:
        t.drop_column('profile_state')
    with op.batch_alter_table('outsideear_conversations') as t:
        for name in ('closed_at', 'end_after', *SIDES):
            t.drop_column(name)
    op.drop_index('ix_outsideear_conversations_request_id', table_name='outsideear_conversations')
    op.create_index('ix_outsideear_conversations_request_id', 'outsideear_conversations', ['request_id'], unique=False)
    with op.batch_alter_table('outsideear_offers') as t:
        t.drop_constraint('uq_outsideear_offer', type_='unique')
        for name in ('visible_at', 'expires_at', 'told'):
            t.drop_column(name)
    with op.batch_alter_table('outsideear_requests') as t:
        t.drop_index('ix_outsideear_requests_status')
        for name in ('verified_only', 'use_pen_name', 'search_until', 'closed_at'):
            t.drop_column(name)
    with op.batch_alter_table('outsideear_advisers') as t:
        t.drop_column('used_month')
        t.drop_column('used_count')
