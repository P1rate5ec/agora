"""questions: one handle for every community ban made before handles existed (review M1). Data only, reversible.

A ban row with no handle for its (community, member) gets a handle with the ban's own id (so an id an admin already
holds keeps working), `source_kind` "legacy", and the ban's reason, author, anonymity and time. Downgrade removes
exactly those handles.

Revision ID: e7c3a9d5b1f2
Revises: b8d2f0a4c3e5
"""
from __future__ import annotations

from alembic import op

revision = "e7c3a9d5b1f2"
down_revision = "b8d2f0a4c3e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "INSERT INTO questions_community_ban_handles "
        "(id, slug, user_id, source_kind, source_id, reason, banned_by, from_anonymous, inert, created_at, updated_at) "
        "SELECT b.id, b.slug, b.user_id, 'legacy', '', b.reason, b.banned_by, b.from_anonymous, false, "
        "b.created_at, b.updated_at FROM questions_community_bans b "
        "WHERE NOT EXISTS (SELECT 1 FROM questions_community_ban_handles h "
        "WHERE h.slug = b.slug AND h.user_id = b.user_id)"
    )


def downgrade() -> None:
    op.execute("DELETE FROM questions_community_ban_handles WHERE source_kind = 'legacy'")
