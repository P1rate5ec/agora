"""Functions other modules may call."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from . import privacy
from . import search as _search


def search_datasets(db: Session, searcher_id: str, text: str, modality: str | None = None,
                    organism: str | None = None) -> dict:
    """No-names search for a HUMAN member (agents are refused): {"search_id", "count", "limited", "datasets":
    [{"ref", modality, organism, size_bucket, conditions, access_terms}]}. Groups are never named; use `ref` with the
    request route. Counts against the member's daily limit."""
    return _search.search(db, searcher_id, text, modality, organism)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    return privacy.export_user_data(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    privacy.delete_user_data(db, user_id)


# Picked up by agora.worker while the module is on.
PERIODIC_JOBS = [("datafinder.expire_and_purge", privacy.expire_and_purge, 86400)]
