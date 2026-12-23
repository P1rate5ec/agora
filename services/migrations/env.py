"""Alembic env: metadata = every module's tables (loaded the same way the app loads them)."""
from __future__ import annotations

from alembic import context

from agora.core import models as _core  # noqa: F401
from agora.core.config import get_settings
from agora.core.db import Base, make_engine
from agora.main import load_modules

load_modules()
target_metadata = Base.metadata

# In the database but not in the models, on purpose: an index on an expression that only Postgres with pgvector has
# (c4e8a2d7f9b1_matching_vector_index.py), so the models (which also build SQLite) cannot declare it.
MIGRATION_ONLY_INDEXES = {"ix_matching_fingerprints_vector_hnsw"}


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
        context.configure(connection=conn, target_metadata=target_metadata, compare_type=True,
                          include_object=include_object)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
