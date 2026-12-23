"""Event subscriptions: a person who joined leaves the waitlist; a deleted account takes its entry with it."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import api, invites


@subscribe("user.age_checked")
def on_joined(db: Session, payload: dict[str, Any]) -> None:
    """The one-time check is what turns a sign-in into a member (account README), so this is "joined". Before it the
    person may still be turned away, and keeps their place."""
    from .membership import user_email

    api.mark_joined(db, user_email(db, str(payload.get("user_id") or "")))


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    """Runs before the account module blanks the e-mail address (erasure.start)."""
    user_id = str(payload.get("user_id") or "")
    api.erase_for_user(db, user_id)
    invites.forget(db, user_id)
