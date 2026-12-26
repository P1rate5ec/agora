"""Offers and needs: create, edit, pause, remove, and the staff review of listings the rule check stopped."""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.embeddings import embed_one
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import graph
from .guard import check_item
from .models import FLItem

ITEM_TTL_DAYS = 90
MAX_LIVE_ITEMS = 40
LIVE = ("draft", "open", "paused", "review", "reserved")
MAX_TAGS = 12
LINK = "/favor-loops"


def aware(dt: datetime | None) -> datetime | None:
    """SQLite drops the time zone; everything stored here is UTC."""
    if dt is None or dt.tzinfo:
        return dt
    return dt.replace(tzinfo=utcnow().tzinfo)


def lapsed(item: FLItem, now: datetime | None = None) -> bool:
    ends = aware(item.expires_at)
    return item.status in ("open", "paused", "draft") and ends is not None and ends <= (now or utcnow())


def item_dict(i: FLItem) -> dict[str, Any]:
    return {"id": i.id, "user_id": i.user_id, "kind": i.kind, "category": i.category, "title": i.title,
            "description": i.description, "tags": i.tags, "hours": i.hours, "band": i.band, "region": i.region,
            "remote_ok": i.remote_ok, "constraints": i.constraints, "status": i.status,
            "via_agent_id": i.via_agent_id, "review_reasons": i.review_reasons,
            "expires_at": aware(i.expires_at), "lapsed": lapsed(i), "created_at": aware(i.created_at)}


def _clean(title: str, description: str, tags: list[str], hours: float, region: str, remote_ok: bool,
           constraints: dict) -> dict[str, Any]:
    title, region = title.strip(), " ".join(region.split())
    if not title or not math.isfinite(hours) or not 0 < hours <= 200:
        raise BadRequest("a title and a number of hours between 0 and 200 are needed")
    if not remote_ok and not region:
        raise BadRequest("say where you can meet, or allow remote help")
    if len(json.dumps(constraints)) > 1000:
        raise BadRequest("constraints are too long")
    tags = list(dict.fromkeys(t.strip().lower()[:40] for t in tags if t.strip()))[:MAX_TAGS]
    return {"title": title, "description": description.strip(), "tags": tags, "hours": hours,
            "band": graph.band_for(hours), "region": region, "remote_ok": remote_ok, "constraints": constraints}


def _screen(data: dict[str, Any], category: str) -> list[str]:
    from agora.modules.moderation import api as mod

    ok, why = mod.check_text(f"{data['title']} {data['description']} {' '.join(data['tags'])} {data['region']}")
    reasons = check_item(data["title"], f"{data['description']} {data['region']}", data["tags"], category)
    return reasons + ([] if ok else why)


def _embed(data: dict[str, Any]) -> list[float]:
    return embed_one(f"{data['title']}. {data['description']} {' '.join(data['tags'])}")


def _check_room(db: Session, owner_id: str) -> None:
    n = db.scalar(select(func.count()).select_from(FLItem).where(FLItem.user_id == owner_id, FLItem.status.in_(LIVE)))
    if (n or 0) >= MAX_LIVE_ITEMS:
        raise Conflict(f"you can have {MAX_LIVE_ITEMS} offers and needs at once; remove one first")


def create_item(db: Session, actor_id: str, kind: str, category: str, title: str, description: str = "",
                tags: list[str] | None = None, hours: float = 1.0, region: str = "", remote_ok: bool = True,
                constraints: dict | None = None) -> FLItem:
    if kind not in ("offer", "need"):
        raise BadRequest("kind must be offer or need")
    data = _clean(title, description, tags or [], hours, region, remote_ok, constraints or {})
    actor = db.get(User, actor_id)
    if actor is None:
        raise NotFound("user not found")
    via_agent = actor.id if actor.is_agent else None
    owner_id = (actor.owner_user_id if actor.is_agent else actor.id) or ""
    if not owner_id:
        raise Forbidden("this agent has no human owner")
    _check_room(db, owner_id)
    reasons = _screen(data, category)
    status = "review" if reasons else ("draft" if via_agent else "open")
    item = FLItem(user_id=owner_id, kind=kind, category=category, embedding=_embed(data), status=status,
                  via_agent_id=via_agent, review_reasons=reasons,
                  expires_at=utcnow() + timedelta(days=ITEM_TTL_DAYS), **data)
    db.add(item)
    db.flush()
    if reasons:
        events.publish(db, "favorloops.item_review", {"item_id": item.id, "reasons": reasons})
    elif via_agent:
        notify(db, owner_id, "favorloops.draft", "Your agent drafted a Favor Loops listing",
               "It is not used until you approve it.", {"item_id": item.id, "link": LINK})
    return item


def own_item(db: Session, item_id: str, user_id: str) -> FLItem:
    """The member's own listing, row-locked (Postgres) so the nightly run cannot take it mid-change."""
    item = db.execute(select(FLItem).where(FLItem.id == item_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()
    if item is None or item.user_id != user_id:
        raise NotFound("item not found")
    return item


def _not_in_loop(item: FLItem) -> None:
    if item.status == "reserved":
        raise Conflict("this item is part of a loop; answer or leave the loop first")


def update_item(db: Session, item_id: str, user_id: str, changes: dict[str, Any]) -> FLItem:
    item = own_item(db, item_id, user_id)
    _not_in_loop(item)
    if item.status in ("used", "withdrawn"):
        raise Conflict("this item is finished; add a new one")
    merged = {k: changes.get(k, getattr(item, k)) for k in
              ("title", "description", "tags", "hours", "region", "remote_ok", "constraints")}
    category = changes.get("category", item.category)
    data = _clean(**merged)
    words_changed = (data["title"], data["description"], data["tags"], data["region"], category) != (
        item.title, item.description, item.tags, item.region, item.category)
    for k, v in data.items():
        setattr(item, k, v)
    item.category = category
    if words_changed:
        item.embedding = _embed(data)
        reasons = _screen(data, category)
        # A listing staff have not cleared stays with staff, whatever the new words are.
        if reasons or item.status in ("review", "rejected"):
            item.status = "review"
            events.publish(db, "favorloops.item_review", {"item_id": item.id, "reasons": reasons})
        item.review_reasons = reasons
    item.expires_at = utcnow() + timedelta(days=ITEM_TTL_DAYS)
    return item


def approve_draft(db: Session, item_id: str, user_id: str) -> FLItem:
    item = own_item(db, item_id, user_id)
    if item.status != "draft":
        raise Conflict("not a draft")
    item.status = "open"
    item.expires_at = utcnow() + timedelta(days=ITEM_TTL_DAYS)
    return item


def pause(db: Session, item_id: str, user_id: str) -> FLItem:
    item = own_item(db, item_id, user_id)
    _not_in_loop(item)
    if item.status != "open":
        raise Conflict("only an open item can be paused")
    item.status = "paused"
    return item


def resume(db: Session, item_id: str, user_id: str) -> FLItem:
    """Un-pause, or list a lapsed item again for another period."""
    item = own_item(db, item_id, user_id)
    if not (item.status == "paused" or (item.status == "open" and lapsed(item))):
        raise Conflict("this item is not paused or lapsed")
    item.status = "open"
    item.expires_at = utcnow() + timedelta(days=ITEM_TTL_DAYS)
    return item


def withdraw(db: Session, item_id: str, user_id: str) -> FLItem:
    item = own_item(db, item_id, user_id)
    _not_in_loop(item)
    if item.status == "used":
        raise Conflict("this favour is already done")
    item.status = "withdrawn"
    return item


def review(db: Session, item_id: str, moderator_id: str, approve: bool) -> FLItem:
    item = db.execute(select(FLItem).where(FLItem.id == item_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()
    if item is None or item.status != "review":
        raise NotFound("nothing to review")
    if item.user_id == moderator_id:
        raise Forbidden("another moderator has to review your own listing")
    item.status = ("draft" if item.via_agent_id else "open") if approve else "rejected"
    item.expires_at = utcnow() + timedelta(days=ITEM_TTL_DAYS)
    notify(db, item.user_id, "favorloops.review", "Your Favor Loops listing was " + ("approved" if approve else "declined"),
           "", {"item_id": item.id, "link": LINK})
    return item


def my_items(db: Session, user_id: str, limit: int | None = None, offset: int = 0) -> list[dict]:
    q = select(FLItem).where(FLItem.user_id == user_id).order_by(FLItem.created_at.desc(), FLItem.id).offset(offset)
    return [item_dict(i) for i in db.execute(q.limit(limit) if limit else q).scalars()]


def review_queue(db: Session, limit: int = 100, offset: int = 0) -> list[dict]:
    q = select(FLItem).where(FLItem.status == "review").order_by(FLItem.created_at, FLItem.id)
    return [item_dict(i) for i in db.execute(q.limit(limit).offset(offset)).scalars()]
