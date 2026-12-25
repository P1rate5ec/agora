"""Writing, correcting, withdrawing and answering thank-yous."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.auth import age_passed
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import GroupMember, User
from agora.core.notify import notify

from . import proof, rules, safety, views
from .models import Assist


def _verified_human(user: User | None) -> bool:
    """All Agora can check today: a member in good standing who passed the age check, not an AI agent."""
    return bool(user and not user.is_agent and user.status == "active" and age_passed(user))


def _lock_pair(db: Session, a: str, b: str) -> None:
    """Serialise gives that touch either person until commit, so two at once cannot both pass the limits.
    (Postgres only; SQLite already runs one writer at a time.)"""
    if db.get_bind().dialect.name == "postgresql":
        for uid in sorted({a, b}):
            db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"assists:{uid}"})


def _locked(db: Session, assist_id: str) -> Assist | None:
    """The row, locked and read afresh, so accept, edit and withdraw cannot cross each other."""
    db.flush()
    return db.scalars(select(Assist).where(Assist.id == assist_id).with_for_update()
                      .execution_options(populate_existing=True)).one_or_none()


def _shared_group(db: Session, a: str, b: str) -> str | None:
    ga = select(GroupMember.group_id).where(GroupMember.user_id == a, GroupMember.left_at.is_(None))
    return db.execute(
        select(GroupMember.group_id).where(
            GroupMember.user_id == b, GroupMember.left_at.is_(None), GroupMember.group_id.in_(ga)
        ).limit(1)
    ).scalar_one_or_none()


def _fields_of(db: Session, user_id: str) -> list[str]:
    try:
        from agora.modules.matching import api as matching_api

        return sorted(matching_api.fields_of(db, user_id))
    except Exception:  # noqa: BLE001 - matching may be missing
        return []


def _given_since(db: Session, giver_id: str, since: Any, receiver_id: str | None = None) -> int:
    """How many this person wrote since then. Withdrawn ones count: withdrawing does not reset a limit."""
    q = select(func.count()).select_from(Assist).where(Assist.giver_id == giver_id, Assist.created_at >= since)
    if receiver_id:
        q = q.where(Assist.receiver_id == receiver_id)
    return db.execute(q).scalar_one()


def _counterparts(db: Session, giver_id: str, receiver_id: str, around: Any) -> list[Assist]:
    """Live thank-yous from giver to receiver close enough in time to count as "back and forth"."""
    window = timedelta(days=rules.RECIPROCAL_WINDOW_DAYS)
    return list(db.scalars(select(Assist).where(
        Assist.giver_id == giver_id, Assist.receiver_id == receiver_id, Assist.status != "withdrawn",
        Assist.created_at >= around - window, Assist.created_at <= around + window)))


def limits(db: Session, user_id: str) -> dict[str, Any]:
    used = _given_since(db, user_id, utcnow() - timedelta(days=1))
    return {"min_text": rules.MIN_TEXT, "max_text": rules.MAX_TEXT, "per_day": rules.PER_DAY,
            "left_today": max(rules.PER_DAY - used, 0), "pair_cooldown_days": rules.PAIR_COOLDOWN_DAYS,
            "kinds": list(rules.CONTEXT_KINDS)}


def give(db: Session, giver_id: str, receiver_id: str, body: str, context_kind: str | None = None,
         context_id: str | None = None, link: str | None = None) -> dict[str, Any]:
    if giver_id == receiver_id:
        raise BadRequest("you cannot give yourself an assist")
    giver, receiver = db.get(User, giver_id), db.get(User, receiver_id)
    if not _verified_human(giver):
        raise Forbidden("only members (not AI agents) who finished sign-up can give assists")
    if receiver is None or receiver.is_agent or not safety.may_reach(db, giver_id, receiver_id):
        raise NotFound("receiver not found")
    body = rules.clean_text(body)
    context_kind = rules.clean_kind(context_kind)
    link = rules.clean_link(link)
    _lock_pair(db, giver_id, receiver_id)
    now = utcnow()
    if _given_since(db, giver_id, now - timedelta(days=1)) >= rules.PER_DAY:
        raise HTTPException(status_code=429, detail="assist rate limit reached; try again tomorrow")
    if _given_since(db, giver_id, now - timedelta(days=rules.PAIR_COOLDOWN_DAYS), receiver_id):
        raise Conflict("you already thanked this person recently")

    back = _counterparts(db, receiver_id, giver_id, now)
    group_id = _shared_group(db, giver_id, receiver_id)
    weight = 1.0
    if back:
        weight *= rules.WEIGHT_RECIPROCAL
        for b in back:
            b.reciprocal, b.weight = True, min(b.weight, rules.WEIGHT_RECIPROCAL)
    if group_id:
        weight *= rules.WEIGHT_SAME_GROUP
    row = Assist(giver_id=giver_id, receiver_id=receiver_id, text=body, context_kind=context_kind,
                 context_id=(context_id or "")[:200] or None, link=link, help_kind=context_kind or "general",
                 giver_fields=_fields_of(db, giver_id), same_group=bool(group_id), reciprocal=bool(back),
                 weight=weight, created_at=now)
    db.add(row)
    db.flush()
    proof.seal(db, row)
    if giver_id not in safety.quieted(db, receiver_id):
        notify(db, receiver_id, "assist.received", "Someone thanked you for your help",
               "Open it to accept it and choose whether it shows on your profile.",
               {"assist_id": row.id, "link": "/assists?tab=received"})
    events.publish(db, "assists.given", {"assist_id": row.id, "giver_id": giver_id, "receiver_id": receiver_id})
    return views.to_dict(row)


def _mine_as_giver(db: Session, assist_id: str, user_id: str) -> Assist:
    a = _locked(db, assist_id)
    if a is None or a.giver_id != user_id:
        raise NotFound("assist not found")
    if a.status != "pending":
        raise Conflict("this was already answered or withdrawn, so it can no longer be changed")
    return a


def edit(db: Session, assist_id: str, user_id: str, body: str, context_kind: str | None,
         link: str | None) -> Assist:
    """Correct a thank-you nobody has answered yet. It is sealed again; the receiver reads the new text."""
    a = _mine_as_giver(db, assist_id, user_id)
    if not safety.may_reach(db, user_id, a.receiver_id):
        raise NotFound("assist not found")
    body, context_kind, link = rules.clean_text(body), rules.clean_kind(context_kind), rules.clean_link(link)
    if (body, context_kind, link) == (a.text, a.context_kind, a.link):
        return a
    if a.edits >= rules.MAX_EDITS:
        raise Conflict("this thank-you was corrected too many times")
    if context_kind != a.context_kind:
        a.context_id = None
    a.text, a.context_kind, a.link, a.edits = body, context_kind, link, a.edits + 1
    a.help_kind = context_kind or "general"
    proof.seal(db, a)
    return a


def withdraw(db: Session, assist_id: str, user_id: str) -> Assist:
    """Take back a thank-you nobody has answered yet. Its words are erased; it still counts toward the limits."""
    a = _mine_as_giver(db, assist_id, user_id)
    a.status, a.visible = "withdrawn", False
    a.text, a.canonical, a.sha256, a.link, a.context_id, a.seal_id = "", "", "", None, None, None
    db.flush()
    for other in _counterparts(db, a.receiver_id, a.giver_id, a.created_at):
        if other.reciprocal and not _counterparts(db, a.giver_id, a.receiver_id, other.created_at):
            other.reciprocal, other.weight = False, rules.WEIGHT_SAME_GROUP if other.same_group else 1.0
    a.reciprocal = False
    db.flush()
    events.publish(db, "assists.withdrawn", {"assist_id": a.id, "giver_id": a.giver_id, "receiver_id": a.receiver_id})
    return a


def respond(db: Session, assist_id: str, user_id: str, accept: bool, visible: bool = True,
            sha256: str | None = None) -> dict[str, Any]:
    """The receiver's answer. `sha256`: the fingerprint of the text they read; refused if it changed since."""
    a = _locked(db, assist_id)
    if a is None or a.receiver_id != user_id or a.status == "withdrawn" \
            or not safety.may_reach(db, user_id, a.giver_id):
        raise NotFound("assist not found")
    if a.status != "pending":
        raise Conflict("already answered")
    if accept and sha256 and sha256 != a.sha256:
        raise Conflict("the writer changed this thank-you; read it again before you accept")
    a.status = "accepted" if accept else "declined"
    a.visible = bool(accept and visible)
    a.accepted_at = utcnow() if accept else None
    db.flush()
    payload = {"assist_id": a.id, "giver_id": a.giver_id, "receiver_id": a.receiver_id}
    if accept:  # reputation credits the receiver on this event, scaled by the anti-gaming weight
        events.publish(db, "assists.accepted", payload | {"weight": a.weight, "same_group": a.same_group,
                                                          "reciprocal": a.reciprocal})
        notify(db, a.giver_id, "assist.accepted", "Your thank-you was accepted", "",
               {"assist_id": a.id, "link": "/assists?tab=given"})
    else:
        events.publish(db, "assists.declined", payload)
    return views.to_dict(a)


def set_visible(db: Session, assist_id: str, user_id: str, visible: bool) -> dict[str, Any]:
    a = _locked(db, assist_id)
    if a is None or a.receiver_id != user_id or a.status == "withdrawn":
        raise NotFound("assist not found")
    if a.status != "accepted":
        raise Conflict("accept the assist first")
    a.visible = visible
    db.flush()
    return views.to_dict(a)


def readable(db: Session, assist_id: str, viewer_id: str) -> Assist:
    """The row, if `viewer_id` may check it: either party, or anyone once it shows on the profile. Missing, hidden
    and forbidden look the same."""
    a = db.get(Assist, assist_id)
    if a is not None and a.status != "withdrawn":
        if viewer_id in (a.giver_id, a.receiver_id):
            return a
        if a.context_kind not in rules.PRIVATE_KINDS \
                and any(r.id == a.id for r in views.shown_on_profile(db, a.receiver_id, viewer_id)) \
                and a.receiver_id in safety.reachable(db, {a.receiver_id}) \
                and not safety.is_blocked(db, viewer_id, a.receiver_id):
            return a
    raise NotFound("assist not found")


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    rows = db.scalars(select(Assist).where(or_(Assist.giver_id == user_id, Assist.receiver_id == user_id))).all()
    given = [views.to_dict(r) | {"canonical": r.canonical} for r in rows if r.giver_id == user_id]
    for g in given:  # whether the receiver shows it is the receiver's business
        del g["visible"]
    return {"assists_given": given,
            "assists_received": [views.to_dict(r) | {"canonical": r.canonical} for r in rows
                                 if r.receiver_id == user_id and r.status != "withdrawn"]}


def delete_user_data(db: Session, user_id: str) -> int:
    """Account deletion removes every thank-you the person wrote or received, on both sides."""
    res = db.execute(delete(Assist).where(or_(Assist.giver_id == user_id, Assist.receiver_id == user_id)))
    return res.rowcount or 0
