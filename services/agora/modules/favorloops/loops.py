"""The life of a proposed loop: answers, confirming each favour, stepping out, expiry and arranging notes.

Every change first takes a row lock on the loop (Postgres), so two people acting at once are handled one after the
other: the last two acceptances cannot both miss each other, and a favour is confirmed (and thanked) exactly once."""
from __future__ import annotations

from datetime import datetime
from itertools import combinations
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify
from agora.core.release_gate import FeatureUnavailable

from .items import LINK, aware
from .models import FLItem, FLLeg, FLLoop, FLMember, FLMessage
from .views import overdue, views

MIN_NOTE = 40
MAX_MESSAGES = 200


def tell(db: Session, user_ids: list[str], kind: str, title: str, body: str, loop_id: str) -> None:
    for uid in dict.fromkeys(u for u in user_ids if u):
        notify(db, uid, f"favorloops.{kind}", title, body, {"loop_id": loop_id, "link": f"{LINK}?loop={loop_id}"})


def members_of(db: Session, loop_id: str) -> list[FLMember]:
    return list(db.execute(select(FLMember).where(FLMember.loop_id == loop_id)
                           .execution_options(populate_existing=True)).scalars())


def legs_of(db: Session, loop_id: str) -> list[FLLeg]:
    return list(db.execute(select(FLLeg).where(FLLeg.loop_id == loop_id).order_by(FLLeg.id)
                           .execution_options(populate_existing=True)).scalars())


def lock(db: Session, loop_id: str) -> FLLoop | None:
    return db.execute(select(FLLoop).where(FLLoop.id == loop_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def _member_loop(db: Session, loop_id: str, user_id: str, *, locked: bool = True) -> FLLoop:
    loop = lock(db, loop_id) if locked else db.get(FLLoop, loop_id)
    member = db.scalar(select(FLMember.id).where(FLMember.loop_id == loop_id, FLMember.user_id == user_id))
    if loop is None or member is None:
        raise NotFound("loop not found")
    return loop


def loop_view(db: Session, loop_id: str, user_id: str) -> dict[str, Any]:
    return views(db, [_member_loop(db, loop_id, user_id, locked=False)], user_id)[0]


def my_loops(db: Session, user_id: str, limit: int | None = None, offset: int = 0) -> list[dict]:
    q = (select(FLLoop).join(FLMember, FLMember.loop_id == FLLoop.id).where(FLMember.user_id == user_id)
         .order_by(FLLoop.created_at.desc(), FLLoop.id).offset(offset))
    return views(db, list(db.execute(q.limit(limit) if limit else q).scalars()), user_id)


def all_may_meet(db: Session, user_ids: list[str]) -> bool:
    """Every pair in the loop: not blocked, both accounts in good standing, rules for younger members."""
    from agora.modules.moderation import api as mod

    return all(mod.may_reach(db, a, b) for a, b in combinations(user_ids, 2))


def _free(db: Session, leg: FLLeg, pause_for: str | None = None) -> None:
    """Give a leg's offer and need back. The person stepping out gets theirs back paused, so the next run does not
    propose it again while they cannot take part."""
    for iid in (leg.offer_id, leg.need_id):
        it = db.get(FLItem, iid)
        if it and it.status == "reserved":
            it.status = "paused" if it.user_id == pause_for else "open"


def _fail(db: Session, leg: FLLeg, note: str, pause_for: str | None = None) -> None:
    leg.status, leg.note = "failed", note
    _free(db, leg, pause_for)


def _settle(db: Session, loop: FLLoop, empty_status: str = "cancelled") -> bool:
    """Close an active loop once no favour is pending."""
    db.flush()
    legs = legs_of(db, loop.id)
    if loop.status != "active" or any(lg.status == "pending" for lg in legs):
        return False
    done = sum(lg.status == "done" for lg in legs)
    loop.status = "completed" if done else empty_status
    if done:
        events.publish(db, "favorloops.completed", {"loop_id": loop.id, "failed_legs": len(legs) - done})
    return True


def cancel(db: Session, loop: FLLoop, status: str, title: str, body: str, *, actor: str | None = None,
           pause_for: str | None = None) -> None:
    """End a whole loop (proposed or active). Favours already confirmed stay confirmed."""
    if loop.status not in ("proposed", "active"):
        return
    for leg in legs_of(db, loop.id):
        if leg.status == "pending":
            _fail(db, leg, "", pause_for)
    done = any(lg.status == "done" for lg in legs_of(db, loop.id))
    loop.status = "completed" if done else status
    db.flush()
    tell(db, [m.user_id for m in members_of(db, loop.id) if m.user_id != actor], status, title, body, loop.id)


def drop_member(db: Session, loop: FLLoop, user_id: str, *, pause: bool = True) -> None:
    """One person is out of an active loop: the favours they give or receive end; the others stay open."""
    for leg in legs_of(db, loop.id):
        if leg.status == "pending" and user_id in (leg.giver_id, leg.receiver_id):
            _fail(db, leg, "", user_id if pause else None)
    db.flush()
    others = [m.user_id for m in members_of(db, loop.id) if m.user_id != user_id]
    if _settle(db, loop):
        tell(db, others, "cancelled", "A favor loop ended", "Someone in it can no longer take part.", loop.id)
    else:
        tell(db, others, "changed", "Someone left your favor loop",
             "Favours that do not involve them are still open. You can still do yours, or step out too.", loop.id)


def expire_loop(db: Session, loop: FLLoop) -> None:
    if loop.status == "proposed":
        cancel(db, loop, "expired", "A favor loop proposal ran out", "Not everyone answered in time.")
        return
    members = [m.user_id for m in members_of(db, loop.id)]
    for leg in legs_of(db, loop.id):
        if leg.status == "pending":
            _fail(db, leg, "")
    _settle(db, loop, "expired")
    tell(db, members, "expired", "A favor loop reached its end date", "Unconfirmed favours were closed.", loop.id)


def _closed_by_rules(db: Session, loop: FLLoop) -> bool:
    """Apply what the nightly job would: past its date, or a pair who may no longer meet."""
    if loop.status not in ("proposed", "active"):
        return False
    if overdue(loop, utcnow()):
        expire_loop(db, loop)
        return True
    if not all_may_meet(db, [m.user_id for m in members_of(db, loop.id)]):
        cancel(db, loop, "cancelled", "A favor loop was cancelled", "It can no longer go ahead.")
        return True
    return False


def respond(db: Session, loop_id: str, user_id: str, accept: bool) -> dict[str, Any]:
    loop = _member_loop(db, loop_id, user_id)
    if loop.status != "proposed":
        raise Conflict("this loop is no longer open for answers")
    if _closed_by_rules(db, loop):
        return loop_view(db, loop_id, user_id)
    members = members_of(db, loop_id)
    next(m for m in members if m.user_id == user_id).accepted = accept
    db.flush()
    ids = [m.user_id for m in members]
    if not accept:
        cancel(db, loop, "declined", "A favor loop was not taken up", "Your offer and need are open again.",
               actor=user_id)
    elif all(m.accepted for m in members):
        loop.status, loop.activated_at = "active", utcnow()
        tell(db, ids, "active", "Your favor loop is on",
             "Everyone accepted. Open the loop to see who is who and arrange the details.", loop_id)
        events.publish(db, "favorloops.activated", {"loop_id": loop_id})
    return loop_view(db, loop_id, user_id)


def leave(db: Session, loop_id: str, user_id: str) -> dict[str, Any]:
    loop = _member_loop(db, loop_id, user_id)
    if loop.status == "proposed":
        return respond(db, loop_id, user_id, False)
    if loop.status != "active":
        raise Conflict("this loop is already over")
    if not any(lg.status == "pending" and user_id in (lg.giver_id, lg.receiver_id) for lg in legs_of(db, loop_id)):
        raise Conflict("your part of this loop is already closed")
    drop_member(db, loop, user_id)
    return loop_view(db, loop_id, user_id)


def _leg_for(db: Session, leg_id: str, user_id: str) -> tuple[FLLeg, FLLoop]:
    leg = db.get(FLLeg, leg_id)
    if leg is None or user_id not in (leg.giver_id, leg.receiver_id):
        raise NotFound("leg not found")
    loop = lock(db, leg.loop_id)
    if loop is None:
        raise NotFound("leg not found")
    db.refresh(leg)
    return leg, loop


def _record_assist(db: Session, leg: FLLeg) -> None:
    try:
        from agora.modules.assists import api as assists_api

        with db.begin_nested():
            out = assists_api.give(db, leg.receiver_id, leg.giver_id, leg.note, "favorloops", leg.loop_id)
        leg.assist_id, leg.assist_error = out["id"], None
    except FeatureUnavailable:  # Assists is switched off: the note itself is the thank-you, nothing to try again
        leg.assist_error = None
    except HTTPException as exc:  # a rule of assists refused: say which, the favour stays confirmed
        leg.assist_error = str(exc.detail)[:200]
    except Exception:  # noqa: BLE001 - assists unavailable; the receiver can try again
        leg.assist_error = "the thank-you could not be recorded"


def _check_words(text: str) -> str:
    from agora.modules.moderation import api as mod

    ok, reasons = mod.check_text(text)
    if not ok:
        from agora.modules.moderation.api import plain_reasons

        raise BadRequest("text not allowed: " + plain_reasons(reasons))
    return text


def confirm_leg(db: Session, leg_id: str, user_id: str, status: str, note: str = "") -> dict[str, Any]:
    if status not in ("done", "failed"):
        raise BadRequest("status must be done or failed")
    leg, loop = _leg_for(db, leg_id, user_id)
    if loop.status != "active":
        raise Conflict("loop is not active")
    if leg.status != "pending":
        raise Conflict("leg already closed")
    if _closed_by_rules(db, loop):
        return loop_view(db, loop.id, user_id)
    note = note.strip()
    if status == "done":
        if user_id != leg.receiver_id:
            raise Forbidden("only the person who received the help can confirm it")
        if len(note) < MIN_NOTE:
            raise BadRequest(f"say what the help was and what it unblocked (at least {MIN_NOTE} characters); it becomes an assist")
        leg.status, leg.note = "done", _check_words(note)
        _record_assist(db, leg)
        for iid in (leg.offer_id, leg.need_id):
            it = db.get(FLItem, iid)
            if it:
                it.status = "used"
        tell(db, [leg.giver_id], "done", "Your favour was confirmed",
             "The person you helped confirmed it. Check your assists to accept their thank-you.", loop.id)
    else:
        _fail(db, leg, _check_words(note[:1000]))
        other = leg.receiver_id if user_id == leg.giver_id else leg.giver_id
        tell(db, [other], "failed", "A favour in your loop will not happen", "Open the loop to see it.", loop.id)
    if _settle(db, loop):
        tell(db, [m.user_id for m in members_of(db, loop.id) if m.user_id != user_id], "finished",
             "Your favor loop is finished", "Every favour in it is closed.", loop.id)
    return loop_view(db, loop.id, user_id)


def retry_assist(db: Session, leg_id: str, user_id: str) -> dict[str, Any]:
    leg, loop = _leg_for(db, leg_id, user_id)
    if user_id != leg.receiver_id:
        raise Forbidden("only the person who received the help can send the thank-you")
    if leg.status != "done" or leg.assist_id or not leg.note or not leg.giver_id:
        raise Conflict("there is no thank-you waiting to be sent")
    _record_assist(db, leg)
    return loop_view(db, loop.id, user_id)


# ---- arranging the favours -----------------------------------------------------------------------------------
def messages(db: Session, loop_id: str, user_id: str) -> list[dict[str, Any]]:
    loop = _member_loop(db, loop_id, user_id, locked=False)
    if loop.activated_at is None:
        return []
    from agora.modules.moderation import api as mod

    hidden = set(mod.blocked_ids(db, user_id))
    rows = db.execute(select(FLMessage, User.display_name).join(User, User.id == FLMessage.user_id, isouter=True)
                      .where(FLMessage.loop_id == loop_id).order_by(FLMessage.created_at, FLMessage.id)
                      .limit(MAX_MESSAGES)).all()
    return [{"id": m.id, "mine": m.user_id == user_id, "name": "You" if m.user_id == user_id else name or "Member",
             "body": m.body, "created_at": aware(m.created_at)} for m, name in rows if m.user_id not in hidden]


def post_message(db: Session, loop_id: str, user_id: str, body: str, now: datetime | None = None) -> list[dict]:
    loop = _member_loop(db, loop_id, user_id)
    if loop.status != "active":
        raise Conflict("notes are open only while the loop is on")
    if _closed_by_rules(db, loop):
        return messages(db, loop_id, user_id)
    body = body.strip()
    if not body:
        raise BadRequest("write something first")
    _check_words(body)
    if (db.scalar(select(func.count()).select_from(FLMessage).where(FLMessage.loop_id == loop_id)) or 0) >= MAX_MESSAGES:
        raise Conflict("this loop has reached its note limit")
    db.add(FLMessage(loop_id=loop_id, user_id=user_id, body=body, created_at=now or utcnow()))
    db.flush()
    tell(db, [m.user_id for m in members_of(db, loop_id) if m.user_id != user_id], "message",
         "New note in your favor loop", "", loop_id)
    return messages(db, loop_id, user_id)
