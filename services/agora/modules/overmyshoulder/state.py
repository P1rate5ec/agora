"""Shared pieces of the request lifecycle: lookups, compare-and-set transitions, events and notification clean-up.

Every state change that two people (or a person and the worker) can race for goes through `transition`: one UPDATE
with the expected old values in its WHERE clause, so the database picks exactly one winner.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import Conflict, NotFound
from agora.core.ids import utcnow

from .models import HelpRequest, Ping

NOTICES = {
    "privacy": "Do not show patient data or anything identifying a person on camera.",
    "unpublished": "Unpublished results you show are shared at your own choice; the helper is not bound by an NDA unless you agree one.",
    "recording": "Recording is off. It can only be turned on if both of you consent.",
    "advice": "Peer help from a fellow researcher, not a certified service engineer; follow your lab's safety rules.",
}
OPEN_STATES = ("dispatching", "matched", "unanswered")


def aware(dt: datetime | None) -> datetime | None:
    """SQLite hands back naive times; they are UTC."""
    if dt is None or dt.tzinfo:
        return dt
    return dt.replace(tzinfo=utcnow().tzinfo)


def get_request(db: Session, request_id: str, lock: bool = False) -> HelpRequest:
    """`lock`: for changing one person's part of a value both people write to (consent, camera notice)."""
    if lock:
        db.flush()
    req = db.get(HelpRequest, request_id, with_for_update=lock, populate_existing=lock)
    if req is None:
        raise NotFound("request not found")
    return req


def transition(db: Session, req: HelpRequest, expect: dict[str, Any], values: dict[str, Any]) -> bool:
    """Apply `values` only if the row still has `expect` (a tuple or list means "one of"). True for the one winner."""
    db.flush()
    stmt = update(HelpRequest).where(HelpRequest.id == req.id)
    for key, want in expect.items():
        col = getattr(HelpRequest, key)
        stmt = stmt.where(col.in_(want) if isinstance(want, tuple | list) else col == want)
    won = db.execute(stmt.values(**values), execution_options={"synchronize_session": False}).rowcount == 1
    db.refresh(req)
    return won


def ping_of(db: Session, req: HelpRequest, user_id: str) -> Ping | None:
    return db.execute(select(Ping).where(Ping.request_id == req.id, Ping.helper_id == user_id)
                      .order_by(Ping.created_at.desc())).scalars().first()


def open_pings(db: Session, request_id: str) -> list[Ping]:
    return list(db.execute(select(Ping).where(Ping.request_id == request_id, Ping.status == "pinged")).scalars())


def close_pings(db: Session, req: HelpRequest, keep: str | None = None) -> None:
    """Close every unanswered ping and withdraw its notification, so a queued push does not arrive hours later."""
    for p in open_pings(db, req.id):
        if p.helper_id == keep:
            continue
        p.status = "closed"
        withdraw(db, p.helper_id, req.id)
    db.flush()


def withdraw(db: Session, user_id: str, request_id: str) -> None:
    from agora.modules.notifications import api as notifications

    notifications.delete_items(db, user_id, "overmyshoulder.ping", {"request_id": request_id})


def party(req: HelpRequest, user_id: str) -> str:
    if user_id == req.requester_id:
        return "requester"
    if user_id == req.helper_id:
        return "helper"
    raise NotFound("request not found")


def can_meet(db: Session, a: str, b: str) -> bool:
    """Both accounts active, no block either way, age rule respected."""
    from agora.modules.moderation import api as moderation

    return moderation.may_reach(db, a, b) and not moderation.is_blocked(db, a, b)


def require_live(req: HelpRequest) -> None:
    if req.state != "matched" or not req.room_name:
        raise Conflict("This help session is not open.")


def event(db: Session, req: HelpRequest, action: str, actor: str | None) -> None:
    events.publish(db, f"overmyshoulder.{action}", {"request_id": req.id, "requester_id": req.requester_id,
                                                   "helper_id": req.helper_id, "actor_id": actor, "state": req.state})
