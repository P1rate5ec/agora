"""Who did it: `actor` on a notification, only where a named human actor is the point of the notification.

Allow-list by kind (every other kind, including anything from Questions, votes, feed likes/reposts/follows and
anonymous activity, never carries an actor). Each entry was checked against its producer:
- `connect_request` (requests/service.create_request: inbox folder only; the body already names the sender),
- `request_accepted` (requests/service.accept: the body already names the new connection),
- `group_invite` (groups/service.invite and groups/membership.offer_invite: the invite list already shows the inviter),
- `chat.message` (notifications/handlers.on_chat_message: the title already names the sender; blocked senders are
  never delivered).
The name is resolved when the list is read, as the recipient may see it now (profile.api.visible_profile): a block
either way, a removed account or a hidden profile gives `actor: null`."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from agora.core.models import User

log = logging.getLogger("agora.notifications")

ACTOR_KEYS: dict[str, str] = {
    "connect_request": "from_user_id",
    "request_accepted": "other_user_id",
    "group_invite": "invited_by",
    "chat.message": "sender_id",
}


def actor_id(kind: str, data: dict[str, Any] | None) -> str | None:
    key = ACTOR_KEYS.get(kind)
    val = (data or {}).get(key) if key else None
    return str(val) if val else None


def resolve(db: Session, recipient_id: str, kind: str, data: dict[str, Any] | None,
            cache: dict[str, dict[str, Any] | None]) -> dict[str, Any] | None:
    uid = actor_id(kind, data)
    if uid is None or uid == recipient_id:
        return None
    if uid not in cache:
        cache[uid] = _lookup(db, recipient_id, uid)
    return cache[uid]


def _lookup(db: Session, recipient_id: str, uid: str) -> dict[str, Any] | None:
    u = db.get(User, uid)
    if u is None or u.status != "active":
        return None
    try:
        from agora.modules.profile.api import visible_profile

        p = visible_profile(db, uid, recipient_id)
    except Exception:  # noqa: BLE001 - fail closed: no actor rather than a name the recipient may not see
        log.warning("safety_check_failed check=visible_profile")
        return None
    if not p:
        return None
    return {"user_id": uid, "display_name": p.get("display_name") or u.display_name}
