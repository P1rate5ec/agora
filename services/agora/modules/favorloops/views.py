"""What a member sees of a loop.

Before everyone accepts, strangers stay anonymous: you see your own two favours (what you give, what you get) and
only the category of the others. Names and every title appear once the loop is on, and never for a pair that has
since blocked each other. A loop that never started shows no one else's words."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.models import User

from .items import aware
from .models import FLItem, FLLeg, FLLoop, FLMember

PROPOSAL_TTL_DAYS = 7
ACTIVE_TTL_DAYS = 60
NOTICE = "No money or points are involved. Nothing starts until every participant accepts."


def respond_by(loop: FLLoop) -> datetime:
    return aware(loop.created_at) + timedelta(days=PROPOSAL_TTL_DAYS)


def finish_by(loop: FLLoop) -> datetime | None:
    return aware(loop.activated_at) + timedelta(days=ACTIVE_TTL_DAYS) if loop.activated_at else None


def overdue(loop: FLLoop, now: datetime) -> bool:
    if loop.status == "proposed":
        return respond_by(loop) <= now
    end = finish_by(loop)
    return loop.status == "active" and end is not None and end <= now


def cycle_from(legs: list[FLLeg], viewer: str) -> list[FLLeg]:
    """Legs in the order help flows, starting with what the viewer gives."""
    by_giver = {lg.giver_id: lg for lg in legs if lg.giver_id}
    out: list[FLLeg] = []
    cur = by_giver.get(viewer)
    while cur and cur not in out:
        out.append(cur)
        cur = by_giver.get(cur.receiver_id)
    return out + sorted((lg for lg in legs if lg not in out), key=lambda lg: lg.id)


def _listing(item: FLItem | None) -> dict[str, Any] | None:
    if item is None:
        return None
    return {"title": item.title, "description": item.description, "category": item.category, "hours": item.hours,
            "remote_ok": item.remote_ok, "region": item.region}


def views(db: Session, loops: list[FLLoop], viewer: str, now: datetime | None = None) -> list[dict[str, Any]]:
    """Views of many loops in a fixed number of queries."""
    from agora.modules.moderation import api as mod

    now = now or utcnow()
    ids = [lp.id for lp in loops]
    legs: dict[str, list[FLLeg]] = defaultdict(list)
    members: dict[str, list[FLMember]] = defaultdict(list)
    for lg in db.execute(select(FLLeg).where(FLLeg.loop_id.in_(ids))).scalars():
        legs[lg.loop_id].append(lg)
    for m in db.execute(select(FLMember).where(FLMember.loop_id.in_(ids))).scalars():
        members[m.loop_id].append(m)
    item_ids = [i for ls in legs.values() for lg in ls for i in (lg.offer_id, lg.need_id)]
    items = {i.id: i for i in db.execute(select(FLItem).where(FLItem.id.in_(item_ids))).scalars()}
    user_ids = {m.user_id for ms in members.values() for m in ms}
    names = {u.id: u.display_name for u in db.execute(select(User).where(User.id.in_(user_ids))).scalars()}
    hidden = set(mod.blocked_ids(db, viewer))
    return [_view(lp, legs[lp.id], members[lp.id], items, names, hidden, viewer, now) for lp in loops]


def _view(loop: FLLoop, legs: list[FLLeg], members: list[FLMember], items: dict[str, FLItem], names: dict[str, str],
          hidden: set[str], viewer: str, now: datetime) -> dict[str, Any]:
    status = "expired" if overdue(loop, now) else loop.status
    started = loop.activated_at is not None
    live = status in ("proposed", "active")
    ordered = cycle_from(legs, viewer)
    labels: dict[str, str] = {viewer: "You"}
    for lg in ordered:
        for uid in (lg.giver_id, lg.receiver_id):
            if uid and uid not in labels:
                labels[uid] = f"Person {'ABCDEFGH'[len(labels)]}" if len(labels) < 8 else "Another person"

    def who(uid: str) -> tuple[str | None, str]:
        """(user id to share, name to show)."""
        if uid == viewer:
            return uid, "You"
        if not uid:
            return None, "Someone who left"
        if not started or uid in hidden:
            return None, labels.get(uid, "Another person")
        return uid, names.get(uid) or labels.get(uid, "Another person")

    out_legs = []
    for lg in ordered:
        offer, need = items.get(lg.offer_id), items.get(lg.need_id)
        gives, gets = lg.giver_id == viewer, lg.receiver_id == viewer
        mine = gives or gets
        others_shared = not (hidden & {lg.giver_id, lg.receiver_id}) and (started or (mine and live))
        see_offer = offer is not None and (offer.user_id == viewer or others_shared)
        see_need = need is not None and (need.user_id == viewer or others_shared)
        giver_id, giver_name = who(lg.giver_id)
        receiver_id, receiver_name = who(lg.receiver_id)
        open_leg = status == "active" and lg.status == "pending"
        out_legs.append({
            "id": lg.id, "giver_id": giver_id, "receiver_id": receiver_id, "giver_name": giver_name,
            "receiver_name": receiver_name, "status": lg.status,
            "category": offer.category if offer else "other",
            "gives": offer.title if see_offer else "", "gets_for_receiver": need.title if see_need else "",
            "offer": _listing(offer) if mine and see_offer else None,
            "need": _listing(need) if mine and see_need else None,
            "you_give": gives, "you_get": gets,
            "can_confirm": open_leg and gets, "can_fail": open_leg and mine,
            "note": lg.note if mine else "",
            "assist_id": lg.assist_id if mine else None,
            "assist_missing": lg.assist_error if mine and lg.status == "done" and not lg.assist_id else None,
        })
    me = next((m for m in members if m.user_id == viewer), None)
    mine = next((lg for lg in out_legs if lg["you_give"]), None)
    return {
        "id": loop.id, "status": status, "size": loop.size, "legs": out_legs, "started": started,
        "summary": f"You give: {mine['gives']}" if mine and mine["gives"] else f"Loop of {loop.size}",
        "my_answer": me.accepted if me else None,
        "accepted_count": sum(1 for m in members if m.accepted),
        "accepted": {m.user_id: m.accepted for m in members if m.user_id == viewer or (started and m.user_id not in hidden)},
        "created_at": aware(loop.created_at), "respond_by": respond_by(loop) if status == "proposed" else None,
        "finish_by": finish_by(loop) if status == "active" else None,
        "can_leave": status == "active" and any(lg["can_fail"] for lg in out_legs),
        "can_message": status == "active", "notice": NOTICE,
    }
