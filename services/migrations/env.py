"""Alembic env: metadata = every module's tables (loaded the same way the app loads them)."""
from __future__ import annotations

from alembic import context

from agora.core import models as _core  # noqa: F401
from agora.core.config import get_settings
from agora.core.db import Base, make_engine
from agora.main import load_modules

load_modules()
target_metadata = Base.metadata

# In the database but not in the models, on purpose: indexes on expressions that only Postgres with an extension has
# (c4e8a2d7f9b1_matching_vector_index.py, 981d4291d57e_search_keyword_indexes.py), so the models (which also build
# SQLite) cannot declare them. The last four (b2d9f4a7c6e1_lookup_indexes.py) are on core tables.
MIGRATION_ONLY_INDEXES = {
    "ix_matching_fingerprints_vector_hnsw", "ix_users_search_trgm", "ix_groups_search_trgm", "ix_feed_posts_search_trgm",
    "ix_integrations_works_search_trgm", "ix_profile_profiles_search_trgm",
    "ix_users_zulip_user_id", "ix_users_mastodon_account_id", "ix_users_email_lower", "ix_groups_status_created_at",
}


def include_object(_obj: object, name: str | None, type_: str, _reflected: bool, _compare_to: object) -> bool:
    return not (type_ == "index" and name in MIGRATION_ONLY_INDEXES)


def run_migrations_offline() -> None:
    context.configure(url=get_settings().database_url, target_metadata=target_metadata, literal_binds=True,
                      include_object=include_object)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = make_engine(get_settings().database_url)  # also probes/creates pgvector
    with engine.connect() as conn:
        if engine.dialect.name == "sqlite":  # tests and local dev only: do not wait for the disk after every statement
            conn.exec_driver_sql("PRAGMA synchronous=OFF")
            conn.commit()
        context.configure(connection=conn, target_metadata=target_metadata, compare_type=True,
                          include_object=include_object)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
