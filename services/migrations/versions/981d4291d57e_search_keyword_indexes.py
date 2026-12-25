"""search: accent folding, typo matching and their indexes (modules/search/keyword.py). Postgres only; elsewhere
nothing happens. Expand-only: two extensions, one function, five indexes.

`pg_trgm` and `unaccent` ship with Postgres and are "trusted": a database owner can create them without being a
superuser. Where one cannot be created the migration still succeeds and search does without it (no typo matching, or
no accent folding); running this again after installing it (downgrade, upgrade) adds what was skipped.
`agora_fold` is immutable so that it can be indexed; `unaccent` itself is only "stable".

Building the indexes blocks writes to those tables, not reads; seconds at a few thousand rows.

Revision ID: 981d4291d57e
Revises: e7a31c94d6b2
"""
from __future__ import annotations

import logging

import sqlalchemy as sa
from alembic import op

revision = "981d4291d57e"
down_revision = "e7a31c94d6b2"
branch_labels = None
depends_on = None

log = logging.getLogger("alembic.runtime.migration")

# The searched text of each table, spelled as keyword.joined() spells it (an index serves only the same expression).
INDEXES = {
    "ix_users_search_trgm": ("users", "display_name"),
    "ix_groups_search_trgm": ("groups", "coalesce(name, '') || ' ' || coalesce(description, '')"),
    "ix_feed_posts_search_trgm": ("feed_posts", "text"),
    "ix_integrations_works_search_trgm": ("integrations_works",
                                          "coalesce(title, '') || ' ' || coalesce(abstract, '')"),
    "ix_profile_profiles_search_trgm": ("profile_profiles", " || ' ' || ".join(
        f"coalesce({c}, '')" for c in ("display_name", "bio", "CAST(topics AS TEXT)", "CAST(fields AS TEXT)",
                                       "CAST(methods AS TEXT)", "CAST(open_questions AS TEXT)",
                                       "CAST(goals AS TEXT)"))),
}


def _extension(bind: sa.engine.Connection, name: str) -> str | None:
    """Create the extension if this server and role allow it; the schema it lives in, or None."""
    try:
        with bind.begin_nested():
            bind.execute(sa.text(f"CREATE EXTENSION IF NOT EXISTS {name}"))
    except sa.exc.DBAPIError as exc:
        log.warning("search: extension %s is not available (%s); search works without it", name, type(exc.orig).__name__)
        return None
    return bind.execute(sa.text("SELECT quote_ident(n.nspname) FROM pg_extension e JOIN pg_namespace n "
                                "ON n.oid = e.extnamespace WHERE e.extname = :n"), {"n": name}).scalar()


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    unaccent = _extension(bind, "unaccent")
    body = f"lower({unaccent}.unaccent('{unaccent}.unaccent'::regdictionary, $1))" if unaccent else "lower($1)"
    op.execute(f"CREATE OR REPLACE FUNCTION agora_fold(text) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT "
               f"AS $fold$ SELECT {body} $fold$")
    trgm = _extension(bind, "pg_trgm")
    if not trgm:
        return
    for name, (table, expr) in INDEXES.items():
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} "
                   f"USING gin ((agora_fold({expr})) {trgm}.gin_trgm_ops)")


def downgrade() -> None:
    """Drops the indexes and the function; the extensions stay (something else may use them)."""
    if op.get_bind().dialect.name != "postgresql":
        return
    for name in INDEXES:
        op.execute(f"DROP INDEX IF EXISTS {name}")
    op.execute("DROP FUNCTION IF EXISTS agora_fold(text)")
