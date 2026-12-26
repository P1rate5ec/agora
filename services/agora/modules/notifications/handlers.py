"""Event subscriptions: core `notify`, chat/feed ingestion, account deletion."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe
from agora.core.models import User

from . import batching, sendcheck, service

log = logging.getLogger("agora.notifications")


def _blocked(db: Session, a: str, b: str) -> bool:
    try:
        from agora.modules.moderation import api as moderation

        return bool(moderation.is_blocked(db, a, b))
    except ImportError:
        return False


# Review L5: every Mastodon notification type keeps its own kind (`feed.<type>`), so per-kind push and filter
# preferences keep matching; titles stay neutral and fixed (audit N12). A type outside this list is `feed.other`.
FEED_TITLES = {"follow": "New follower", "follow_request": "New follow request", "mention": "You were mentioned",
               "favourite": "Someone liked your post", "reblog": "Someone reposted your post",
               "status": "New post from someone you follow", "poll": "A poll has ended",
               "update": "A post you interacted with was edited", "quote": "Someone quoted your post",
               "other": "New activity"}


@subscribe("notify")
def on_notify(db: Session, p: dict[str, Any]) -> None:
    service.deliver(db, p["user_id"], p["kind"], p["title"], p.get("body", ""), p.get("data") or {},
                    quiet=bool(p.get("quiet")))


@subscribe("chat.message")
def on_chat_message(db: Session, p: dict[str, Any]) -> None:
    """Mentions and DMs: `recipient_user_ids` are the users who should be told."""
    sender = p.get("user_id")
    name = ""
    if sender and (u := db.get(User, sender)):
        name = u.display_name
    for rid in dict.fromkeys(p.get("recipient_user_ids") or []):
        if rid == sender or (sender and (_blocked(db, rid, sender) or sendcheck.muted(db, rid, sender))):
            continue
        ref = f"chat:{p['message_id']}" if p.get("message_id") else None
        # Audit N12: a reference, never the text: the app shows the message from the chat engine after unlock.
        data = {k: p[k] for k in ("message_id", "group_id", "stream", "topic") if k in p} \
            | {k: p[k] for k in ("conversation_id", "channel_id") if p.get(k)} | {"sender_id": sender}
        place = batching.place_of("chat.message", data)
        service.deliver(db, rid, "chat.message", f"New message from {name}" if name else "New message",
                        "", data | ({batching.NAME: name} if place else {}), source="chat", ref=ref, place=place)


@subscribe("feed.notification")
def on_feed_notification(db: Session, p: dict[str, Any]) -> None:
    """Mastodon notification (follow, mention, favourite, reblog...). Payload keys are best-effort."""
    uid = p.get("user_id") or p.get("recipient_user_id")
    if not uid:
        return
    actor = p.get("from_user_id") or p.get("actor_user_id")
    if actor and (_blocked(db, uid, actor) or sendcheck.muted(db, uid, str(actor))):
        return
    typ = str(p.get("type") or "other")
    if typ not in FEED_TITLES:
        typ = "other"
    ref = f"feed:{p['id']}" if p.get("id") else None
    # Audit N12 (least data): a neutral title and a reference, never post text (nor a title taken from the payload).
    # The app opens the post from the feed (status_id / url) after unlock.
    data = {k: p[k] for k in ("status_id", "url", "id") if k in p}
    service.deliver(db, uid, f"feed.{typ}", FEED_TITLES[typ], "", data, source="feed", ref=ref,
                    place=batching.place_of(f"feed.{typ}", data))


@subscribe("user.deleted")
def on_user_deleted(db: Session, p: dict[str, Any]) -> None:
    if p.get("user_id"):
        service.purge_user(db, p["user_id"])
