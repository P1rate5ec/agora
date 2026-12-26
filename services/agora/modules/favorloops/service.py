"""Favor Loops logic. Listings are in items.py, loops in loops.py, what members see in views.py, the nightly run
in finder.py; this file is the one the router and `api.py` import, plus export and erasure."""
from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .finder import find_loops
from .items import (
    approve_draft,
    create_item,
    item_dict,
    my_items,
    pause,
    resume,
    review,
    review_queue,
    update_item,
    withdraw,
)
from .loops import (
    MIN_NOTE,
    cancel,
    confirm_leg,
    drop_member,
    leave,
    lock,
    loop_view,
    members_of,
    messages,
    my_loops,
    post_message,
    respond,
    retry_assist,
)
from .models import FLItem, FLLeg, FLMember, FLMessage
from .views import PROPOSAL_TTL_DAYS

__all__ = [
    "MIN_NOTE", "PROPOSAL_TTL_DAYS", "approve_draft", "confirm_leg", "create_item", "delete_user_data",
    "export_user_data", "find_loops", "item_dict", "leave", "loop_view", "member_gone", "messages", "my_items",
    "my_loops", "pair_blocked", "pause", "post_message", "respond", "resume", "retry_assist", "review",
    "review_queue", "update_item", "withdraw",
]


def _loops_of(db: Session, user_id: str) -> list[str]:
    return sorted(set(db.scalars(select(FLMember.loop_id).where(FLMember.user_id == user_id))))


def member_gone(db: Session, user_id: str) -> None:
    """Banned, deactivated or deleted: proposals end, and in loops already on only their favours end."""
    for loop_id in _loops_of(db, user_id):
        loop = lock(db, loop_id)
        if loop is None:
            continue
        if loop.status == "proposed":
            cancel(db, loop, "cancelled", "A favor loop was cancelled", "It can no longer go ahead.", actor=user_id)
        elif loop.status == "active":
            drop_member(db, loop, user_id)


def pair_blocked(db: Session, a: str, b: str) -> None:
    """A block ends every open loop the two share. Nobody is told why."""
    for loop_id in sorted(set(_loops_of(db, a)) & set(_loops_of(db, b))):
        loop = lock(db, loop_id)
        if loop is not None and b in {m.user_id for m in members_of(db, loop_id)}:
            cancel(db, loop, "cancelled", "A favor loop was cancelled", "It can no longer go ahead.")


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    notes = db.scalars(select(FLMessage).where(FLMessage.user_id == user_id).order_by(FLMessage.created_at))
    return {"items": my_items(db, user_id), "loops": my_loops(db, user_id),
            "notes": [{"loop_id": m.loop_id, "body": m.body, "created_at": m.created_at} for m in notes]}


def delete_user_data(db: Session, user_id: str) -> int:
    member_gone(db, user_id)
    db.flush()
    n = 0
    for row in db.scalars(select(FLMember).where(FLMember.user_id == user_id)):
        db.delete(row)
        n += 1
    for lg in db.scalars(select(FLLeg).where(or_(FLLeg.giver_id == user_id, FLLeg.receiver_id == user_id))):
        lg.note, lg.assist_error = "", None
        lg.giver_id = "" if lg.giver_id == user_id else lg.giver_id
        lg.receiver_id = "" if lg.receiver_id == user_id else lg.receiver_id
    for model in (FLItem, FLMessage):
        for row in db.scalars(select(model).where(model.user_id == user_id)):
            db.delete(row)
            n += 1
    db.flush()
    return n
