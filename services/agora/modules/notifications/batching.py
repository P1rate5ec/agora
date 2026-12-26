"""One line for one place: messages in a conversation and reactions to a post are counted on the item that is already
there and unread, instead of filling the list with the same sentence.

The item keeps its first reference and message (opening it lands on the first thing not seen), moves to the top and says
how many: "4 new messages from Ada". References of what was counted are kept on the item (never shown), so an event that
arrives twice counts once. Once the item is read, the next event makes a new one."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import NotificationItem, PushOutbox

PLACE, REFS, NAME = "_place", "_refs", "_name"  # keys of `data` that stay inside this module (actors.view drops them)
INSIDE = (PLACE, REFS, NAME)
KEEP_REFS = 200
LOOK_BACK = 50  # newest unread items of the kind that are looked at
FRESH = timedelta(hours=24)  # an older unread item is left alone: what happens now is news of its own
PUSH_AGAIN = timedelta(minutes=3)  # a conversation that goes on calls again after this long, not at every message
# {n} = how many. Kinds not listed never push again for the same item.
TITLES = {"feed.favourite": "Your post got {n} likes", "feed.reblog": "Your post was reposted {n} times",
          "feed.quote": "Your post was quoted {n} times"}


@dataclass(frozen=True)
class Added:
    item: NotificationItem | None = None  # the item that now counts this event; None: there was none, make one
    push: bool = True
    replay: bool = False  # this very event was counted before


def place_of(kind: str, data: dict[str, Any]) -> str | None:
    """What the event belongs to: a conversation (with its topic) or a post. None: nothing to count it on."""
    if kind == "chat.message":
        spot = data.get("conversation_id") or data.get("channel_id") or data.get("group_id")
        return f"{spot}|{data.get('topic') or ''}" if spot else None
    return str(data["status_id"]) if kind in TITLES and data.get("status_id") else None


def _title(kind: str, count: int, name: str) -> str:
    if kind in TITLES:
        return TITLES[kind].format(n=count)
    return f"{count} new messages" + (f" from {name}" if name else "")


def add(db: Session, user_id: str, kind: str, place: str, ref: str | None, data: dict[str, Any],
        now: datetime) -> Added:
    from .mail import aware

    rows = db.scalars(select(NotificationItem).where(
        NotificationItem.user_id == user_id, NotificationItem.kind == kind, NotificationItem.read_at.is_(None))
        .order_by(NotificationItem.created_at.desc()).limit(LOOK_BACK))
    item = next((i for i in rows if (i.data or {}).get(PLACE) == place and (aware(i.created_at) or now) > now - FRESH), None)
    if item is None:
        return Added()
    had = dict(item.data or {})
    refs = list(had.get(REFS) or [])
    if ref and ref in refs:
        return Added(replay=True)
    count = int(had.get("count") or 1) + 1
    same = had.get("sender_id") == data.get("sender_id")
    name = str(had.get(NAME) or "") if same else ""
    had |= {"count": count, REFS: [*refs, *([ref] if ref else [])][-KEEP_REFS:], NAME: name}
    if not same:
        had["sender_id"] = None  # several people: the line names none of them
    item.data, item.title, item.created_at = had, _title(kind, count, name), max(now, aware(item.created_at) or now)
    db.flush()
    return Added(item, push=kind not in TITLES and not _pushed_lately(db, item.id, now))


def _pushed_lately(db: Session, item_id: str, now: datetime) -> bool:
    return db.scalar(select(PushOutbox.id).where(PushOutbox.item_id == item_id, PushOutbox.status.in_(
        ("pending", "sending")) | (PushOutbox.created_at > now - PUSH_AGAIN)).limit(1)) is not None
