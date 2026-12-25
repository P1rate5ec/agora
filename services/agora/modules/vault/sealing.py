"""Timestamp a content commitment with the seal module, without ever losing the member's entry over it."""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from agora.core.release_gate import FeatureUnavailable

log = logging.getLogger("agora.vault")


def seal_commitment(db: Session, owner_id: str, commitment: str, kind: str, meta: dict) -> str | None:
    """The seal id, or None when the seal module is missing, off or failing: the content is kept and the
    `seal_pending` job seals it later (the proof then honestly shows that later time)."""
    try:
        from agora.modules.seal import api as seal_api

        with db.begin_nested():
            return seal_api.seal_hash(db, owner_id, commitment, kind, meta)["seal_id"]
    except (ImportError, FeatureUnavailable):
        return None
    except Exception as exc:  # noqa: BLE001 - a clash or a provider failure must not lose the content
        log.warning("seal_failed kind=%s error=%s", kind, type(exc).__name__)
        return None


def timestamp_of(db: Session, seal_id: str | None) -> dict | None:
    if not seal_id:
        return None
    try:
        from agora.modules.seal import api as seal_api

        s = seal_api.get_seal(db, seal_id)
    except (ImportError, FeatureUnavailable):
        return None
    return s["timestamp"] if s else None
