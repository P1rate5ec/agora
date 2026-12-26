"""What push notifications reveal (audit N12): generic lock-screen text by default, references not text, retention.

Push goes through Apple, Google and browser push servers and shows on locked screens, so by default a push carries only
a generic title ("New message on Agora"), the kind and the item id; the app loads the real item after unlock. The
member's "show previews" setting (`push_include_body`) sends the real title and body. Chat notifications store no
message text in Agora. For some features the name alone says something about the member (PRIVATE_MODULES): their
notifications are always generic outside the app, previews or not. `prune_items` (daily job) is the retention.
Rollback: return the real title from `push_payload`; nothing else depends on it.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import kinds
from .models import NotificationItem, NotificationPreference, PushDevice


def _prefs(db: Session, user_id: str) -> NotificationPreference:
    from .service import get_prefs

    return get_prefs(db, user_id)


GENERIC_PUSH_TITLE = "New notification on Agora"
GENERIC_PUSH_TITLES = {"chat": "New message on Agora", "feed": "New activity on Agora", "security": "Security notice from Agora"}
# That a member uses one of these is private in itself: no title, text or kind of theirs reaches a push server, a locked
# screen or a digest e-mail, whatever the preview settings say. The app shows the real item.
# Which ones is declared in the table of kinds ("private": true): Outside Ear, secure messages, the Anomaly Drawer,
# handovers, references, what moderation decided about the member, and staff alarms.
PRIVATE_MODULES = frozenset(m for s in kinds.table().kinds.values() if s.private and (m := s.module))
PRIVATE_KIND = "agora.update"


def is_private(kind: str) -> bool:
    return kinds.spec(kind).private


def outside_kind(kind: str) -> str:
    """The kind as push servers see it."""
    return PRIVATE_KIND if is_private(kind) else kind


def generic_title(kind: str) -> str:
    return GENERIC_PUSH_TITLES.get(kind.split(".", 1)[0], GENERIC_PUSH_TITLE)


def push_payload(prefs: NotificationPreference, kind: str, title: str, body: str, item_id: str | None,
                 own_test: bool = False) -> dict:
    """What leaves Agora through Apple/Google/browser push servers and shows on a locked screen (audit N12).
    Default: a generic title, no body: group, person and message names stay in the app, which fetches the item by
    `item_id` after unlock. The member's "show previews" setting (push_include_body) sends the real title and body, except for PRIVATE_MODULES."""
    # The member's own test notification has a fixed, non-sensitive title; it shows as written.
    message: dict = {"title": title[:300] if own_test else generic_title(kind), "kind": kind, "item_id": item_id}
    if prefs.push_include_body and not is_private(kind):
        message["title"] = title[:300]
        if body:
            message["body"] = body[:200]
    return message


def relay_payload(db: Session, platform: str, token: str, raw: dict) -> dict:
    """A chat-engine push for one device, with what the lock screen shows made generic unless that device's member
    turned previews on. iOS shows `aps.alert` before any app code runs, so it is rewritten here; Android payloads are
    data the app renders itself (left unchanged here; the engine already redacts message content)."""
    if platform != "ios" or not isinstance(raw.get("aps"), dict):
        return raw
    dev = db.execute(select(PushDevice).where(PushDevice.token == token)).scalar_one_or_none()
    if dev is not None and _prefs(db, dev.user_id).push_include_body:
        return raw
    return {**raw, "aps": {**raw["aps"], "alert": {"title": GENERIC_PUSH_TITLES["chat"], "body": ""}}}


RETENTION_DAYS = 180  # in-app notifications older than this are deleted
CHAT_TEXT_KINDS = ("chat.",)


def prune_items(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Retention (audit N12): drop in-app items older than RETENTION_DAYS and clear any chat or feed text stored
    before those notifications became reference-only (feed mentions kept up to 200 characters of the post).
    Idempotent: only the body is cleared; title, reference and link stay, so the item still opens the post."""
    now = now or utcnow()
    old = db.execute(delete(NotificationItem).where(NotificationItem.created_at < now - timedelta(days=RETENTION_DAYS))
                     .execution_options(synchronize_session=False)).rowcount or 0
    cleared = {}
    for source in ("chat", "feed"):
        cleared[source] = db.execute(
            update(NotificationItem).where(NotificationItem.source == source, NotificationItem.body != "")
            .values(body="").execution_options(synchronize_session=False)).rowcount or 0
    db.flush()
    return {"deleted": int(old), "chat_text_cleared": int(cleared["chat"]), "feed_text_cleared": int(cleared["feed"])}
