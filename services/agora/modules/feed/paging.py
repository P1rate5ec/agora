"""Cursor paging for Home, For you and a member's own posts list.

Home passes the cursor straight to the feed engine (`max_id`, as the engine pages): the cursor of a page is the last
raw item's `timeline_id` (a repost's own id) or `id`, taken BEFORE Agora drops blocked or muted authors, so nothing is
skipped. `next_max_id` is null once the engine returns an empty page (a page shorter than asked can still be followed
by more: the engine may hide filtered posts), so a client may see one last empty page.

For you is ranked, not chronological, so its cursor is a position in a short-lived snapshot of the ranked list
(`feed_foryou_snapshots`, one row per member, status ids + score + why only, never post text, gone after
SNAPSHOT_TTL or after the last page). Every later page is re-read from the engine with the member's own token and
passes the same block/mute filters again, so a post deleted, hidden or blocked meanwhile drops out."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete
from sqlalchemy.orm import Session

from agora.core.bridge import get_social_bridge
from agora.core.ids import utcnow
from agora.core.models import User

from . import interactions, service, suggest
from .models import FeedForYouSnapshot

PAGE_MAX = 40  # the engine returns at most 40 per call
SNAPSHOT_SIZE = 100  # ranked posts kept per snapshot (the ranker's own maximum)
SNAPSHOT_TTL = timedelta(minutes=15)
CURSOR_PREFIX = "fy1."


def clamp(limit: int, top: int = PAGE_MAX) -> int:
    return min(max(int(limit), 1), top)


def raw_cursor(raw: list[dict[str, Any]]) -> str | None:
    if not raw:
        return None
    last = raw[-1]
    return str(last.get("timeline_id") or last.get("id"))


def home_page(db: Session, me: User, limit: int, max_id: str | None) -> dict[str, Any]:
    acct = service.require_account(me)
    raw = get_social_bridge().home_timeline(acct, limit=clamp(limit), max_id=max_id) or []
    items = interactions.decorate(db, me, service.enrich(db, list(raw), me.id))
    return {"items": items, "feed_linked": True, "next_max_id": raw_cursor(raw)}


# ---- For you
def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


class CursorExpired(HTTPException):
    def __init__(self) -> None:
        super().__init__(status_code=410, detail={"code": "cursor_expired",
                                                  "message": "This list changed. Reload For you to start again."})


def _parse(cursor: str) -> tuple[str, int]:
    try:
        assert cursor.startswith(CURSOR_PREFIX)
        sid, off = cursor[len(CURSOR_PREFIX):].rsplit(".", 1)
        return sid, max(int(off), 0)
    except (AssertionError, ValueError) as exc:
        raise CursorExpired() from exc


def _entry(item: dict[str, Any]) -> dict[str, Any]:
    return {"id": str(item["id"]), "score": item.get("score"), "in_network": item.get("in_network"),
            "why": item.get("why"), "boosted_by_account_id": item.get("boosted_by_account_id"),
            "timeline_id": item.get("timeline_id")}


KEPT = ("score", "in_network", "why", "boosted_by_account_id", "timeline_id")


def start_snapshot(db: Session, me: User, ranked: list[dict[str, Any]], limit: int, meta: dict[str, Any]) -> dict[str, Any]:
    """First page: keep the ranked list (already filtered), answer with its first `limit` items, decorated for the
    member (only those: the engine reads at most 40 statuses per call)."""
    now = utcnow()
    db.execute(delete(FeedForYouSnapshot).where(
        (FeedForYouSnapshot.user_id == me.id) | (FeedForYouSnapshot.expires_at < now)))
    nxt = None
    if len(ranked) > limit:
        snap = FeedForYouSnapshot(user_id=me.id, items=[_entry(i) for i in ranked], meta=meta,
                                  expires_at=now + SNAPSHOT_TTL)
        db.add(snap)
        db.flush()
        nxt = f"{CURSOR_PREFIX}{snap.id}.{limit}"
    db.flush()
    return {"items": interactions.decorate(db, me, ranked[:limit]), "feed_linked": True, **meta, "next_max_id": nxt}


def _reread(me: User, ids: list[str]) -> dict[str, dict[str, Any]]:
    """Statuses as the member sees them now (their own token). No such engine call: nothing (fail closed)."""
    read = getattr(get_social_bridge(), "statuses_as", None)
    if not callable(read) or not ids:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for i in range(0, len(ids), 40):
        out.update({str(s["id"]): s for s in read(service.require_account(me), ids[i:i + 40]) or []})
    return out


def next_page(db: Session, me: User, cursor: str, limit: int) -> dict[str, Any]:
    snap_id, offset = _parse(cursor)
    snap = db.get(FeedForYouSnapshot, snap_id)
    if snap is None or snap.user_id != me.id or _aware(snap.expires_at) < utcnow():
        raise CursorExpired()
    entries = list(snap.items or [])[offset:offset + limit]
    end = offset + limit >= len(snap.items or [])
    fresh = _reread(me, [e["id"] for e in entries])
    statuses = [fresh[e["id"]] for e in entries if e["id"] in fresh]
    # An author may have switched suggestions off since the list was ranked (and the member may have unfollowed them).
    hidden = suggest.unsuggestable(db, me, {str(s.get("account_id") or "") for s in statuses})
    statuses = [s for s in statuses if str(s.get("account_id") or "") not in hidden]
    enriched = {str(s["id"]): s for s in service.enrich(db, statuses, me.id)}
    items = []
    for e in entries:
        item = enriched.get(e["id"])
        if item is None:
            continue
        item.update({k: e[k] for k in KEPT if e.get(k) is not None})
        items.append(item)
    meta = dict(snap.meta or {})
    if end:
        db.delete(snap)
        db.flush()
    return {"items": interactions.decorate(db, me, items), "feed_linked": True, **meta,
            "next_max_id": None if end else f"{CURSOR_PREFIX}{snap_id}.{offset + limit}"}
