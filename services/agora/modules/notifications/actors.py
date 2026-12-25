"""Who did it: `actor` on a notification, only where a named human actor is the point of the notification.

Allow-list by kind (every other kind, including anything from Questions, votes, feed likes/reposts/follows and
anonymous activity, never carries an actor). Each entry was checked against its producer:
- `connect_request` (requests/service.create_request: inbox folder only; the body already names the sender),
- `request_accepted` (requests/service.accept: the body already names the new connection),
- `group_invite` (groups/service.invite and groups/membership.offer_invite: the invite list already shows the inviter),
- `chat.message` (notifications/handlers.on_chat_message: the title already names the sender; blocked senders are
  never delivered).
The name is resolved when the list is read, as the recipient may see it now (profile.api.visible_names, one batch per
page). An item about or caused by someone the recipient may no longer see (a block either way, an account that may not
be reached) is shown neutral: generic title, no body, no actor, no id of that person (`view`)."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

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


NEUTRAL_BODY = ""


def names_for(db: Session, recipient_id: str, items: list[Any]) -> dict[str, str]:
    """{member id: name as the recipient may see it now} for every member the items name, in one batch
    (profile.api.visible_names). Members the recipient may not see are left out. Fails closed (an empty answer)."""
    from .sendcheck import subject_id

    ids = {uid for i in items if (uid := subject_id(i.kind, i.data)) and uid != recipient_id}
    if not ids:
        return {}
    try:
        from agora.modules.profile.api import visible_names

        return dict(visible_names(db, ids, recipient_id))
    except Exception:  # noqa: BLE001 - fail closed: no names rather than names the recipient may not see
        log.warning("safety_check_failed check=visible_names")
        return {}


def view(recipient_id: str, kind: str, title: str, body: str, data: dict[str, Any] | None,
         names: dict[str, str]) -> dict[str, Any]:
    """{title, body, data, actor} as the recipient may see the item now. An item about or caused by someone the
    recipient may no longer see (a block either way, banned, deactivated, deleted, held) keeps only a generic title:
    no name, no text, no id to open (the same answer for every reason)."""
    from .batching import INSIDE
    from .pushprivacy import generic_title
    from .sendcheck import subject_id

    data = {k: v for k, v in (data or {}).items() if k not in INSIDE}
    uid = subject_id(kind, data)
    if uid and uid != recipient_id and uid not in names:
        kept = {k: v for k, v in data.items() if not (isinstance(v, str) and uid in v)}
        return {"title": generic_title(kind), "body": NEUTRAL_BODY, "data": kept, "actor": None, "hidden": True}
    actor = None
    if uid and uid != recipient_id and actor_id(kind, data) == uid:
        actor = {"user_id": uid, "display_name": names[uid]}
    return {"title": title, "body": body, "data": data, "actor": actor, "hidden": False}
