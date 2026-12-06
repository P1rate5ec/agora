"""What other modules may call. Import lazily and degrade gracefully if this module is missing."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from . import service
from .filter import check_text as _check_text


def is_blocked(db: Session, a: str, b: str) -> bool:
    """True if either user blocked the other."""
    return service.is_blocked(db, a, b)


def blocked_ids(db: Session, user_id: str) -> set[str]:
    """Ids of users blocked by, or blocking, `user_id`."""
    return service.blocked_ids(db, user_id)


def check_text(text: str) -> tuple[bool, list[str]]:
    """(allowed, reasons). Conservative filter; see filter.py."""
    return _check_text(text)


def allow_action(db: Session, user_id: str, action: str, limit: int, per_seconds: int) -> bool:
    """DB-backed sliding-window rate limit. Records the attempt when allowed."""
    return service.allow_action(db, user_id, action, limit, per_seconds)


def report(db: Session, reporter_id: str, kind: str, target_id: str, reason: str, details: str = "") -> str:
    """File a report into the moderation queue. Returns the report id. kind: user|chat_message|feed_status|profile|group|agent|other."""
    return service.create_report(db, reporter_id, kind, target_id, reason, details).id


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """This module's data about the user (GDPR export)."""
    return service.export_user_data(db, user_id)
