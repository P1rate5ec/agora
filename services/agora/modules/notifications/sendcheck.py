"""The last check before a queued push or e-mail leaves Agora (release registry + the one contact rule).

A row can wait in the outbox (quiet hours, retries, the worker's interval). When it is sent the rules are read again:
- its kind belongs to a module that is switched off now,
- the recipient may no longer be reached (banned, deactivated, deleted, age-held, never checked),
- the person who caused it (`actor_id`, stored with the row) may no longer be reached, a block now stands between
  them and the recipient, or the recipient muted them.
- it is the notice about new people who fit, and the member turned that notice off since.
Any of these drops the row: status "dropped", never sent, never retried. Security notices about the account itself
(`security.*`) are exempt: they are about the recipient's own account and must arrive."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from . import actors, hidden
from .mail import is_security

log = logging.getLogger("agora.notifications")

# Data keys that name the person who caused a notification, beyond actors.ACTOR_KEYS (which are also shown).
SUBJECT_KEYS: dict[str, str] = {"matching.collision": "user_id"}
NEW_FIT = "matching.new_fit"
GENERIC_KEYS = ("actor_id", "actor_user_id", "from_user_id", "sender_id")


def subject_id(kind: str, data: dict[str, Any] | None) -> str | None:
    """The member a notification is about or was caused by, when its data names one."""
    data = data or {}
    uid = actors.actor_id(kind, data)
    if uid is None and kind in SUBJECT_KEYS:
        uid = data.get(SUBJECT_KEYS[kind])
    if uid is None:
        uid = next((data[k] for k in GENERIC_KEYS if data.get(k)), None)
    return str(uid) if uid else None


def _mod() -> Any:
    from agora.modules.moderation import api  # core module: an import error fails the pass (rows stay queued)

    return api


def muted(db: Session, user_id: str, other: str) -> bool:
    """The member muted `other`: what they do makes no noise."""
    return other in _mod().muted_ids(db, user_id)


def kept_away(db: Session, user_id: str, kind: str, actor_id: str | None) -> str | None:
    """"blocked" / "muted" when the person who caused this is kept away from the member, else None."""
    if not actor_id or actor_id == user_id or is_security(kind):
        return None
    if _mod().is_blocked(db, user_id, actor_id):
        return "blocked"
    return "muted" if muted(db, user_id, actor_id) else None


def drop_reason(db: Session, user_id: str, kind: str, actor_id: str | None = None) -> str | None:
    """Why this row must not be sent now, or None. Reasons stay in the row only (never shown to anyone)."""
    if is_security(kind):
        return None
    if hidden.kind_hidden(kind):
        return "module_off"
    if kind == NEW_FIT:  # the member can turn this one off where they turned it on, outside the notification settings
        from agora.modules.matching.api import new_fit_wanted

        if not new_fit_wanted(db, user_id):
            return "turned_off"
    mod = _mod()
    if not mod.is_reachable(db, user_id):
        return "recipient"
    if actor_id and actor_id != user_id and (not mod.is_reachable(db, actor_id) or kept_away(db, user_id, kind, actor_id)):
        return "actor"
    return None
