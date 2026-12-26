"""indexes for lookups that read a whole table: engine ids and e-mail on users, newest questions and groups, webhook
clean-up, escrow webhooks, and references between modules

The three on `users` and the one on `groups` are only here, not in the models (migrations/env.py
MIGRATION_ONLY_INDEXES): every chat message and feed post finds its author by the engine's account id, and people are
found by e-mail whatever its capitals.

Revision ID: b2d9f4a7c6e1
Revises: 4b9e27d1c0f8
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b2d9f4a7c6e1"
down_revision = "4b9e27d1c0f8"
branch_labels = None
depends_on = None

INDEXES: list[tuple[str, str, list]] = [
    ("ix_users_zulip_user_id", "users", ["zulip_user_id"]),
    ("ix_users_mastodon_account_id", "users", ["mastodon_account_id"]),
    ("ix_users_email_lower", "users", [sa.text("lower(email)")]),
    ("ix_groups_status_created_at", "groups", ["status", "created_at"]),
    ("ix_questions_questions_created_at", "questions_questions", ["created_at"]),
    ("ix_bridge_chat_seen_created_at", "bridge_chat_seen", ["created_at"]),
    ("ix_bridge_webhook_deliveries_created_at", "bridge_webhook_deliveries", ["created_at"]),
    ("ix_requests_interviews_interview_group_id", "requests_interviews", ["interview_group_id"]),
    ("ix_seal_proofs_status", "seal_proofs", ["status"]),
    ("ix_agents_approvals_agent_id", "agents_approvals", ["agent_id"]),
    ("ix_escrow_deals_hold_ref", "escrow_deals", ["hold_ref"]),
    ("ix_escrow_deals_seller_account", "escrow_deals", ["seller_account"]),
    ("ix_escrow_events_actor_id", "escrow_events", ["actor_id"]),
    ("ix_publishing_deposits_version_id", "publishing_deposits", ["version_id"]),
    ("ix_secondopinion_escalations_context_id", "secondopinion_escalations", ["context_id"]),
    ("ix_secondopinion_escalations_deal_id", "secondopinion_escalations", ["deal_id"]),
    ("ix_tally_deliveries_status", "tally_deliveries", ["status"]),
]


def upgrade() -> None:
    for name, table, columns in INDEXES:
        op.create_index(name, table, columns)


def downgrade() -> None:
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table)
