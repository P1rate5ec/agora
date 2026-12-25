"""The private, expiring, encrypted-at-rest conversation between a requester and one adviser.

It looks the same to the other side however it ends: closed by hand, expired, or an account gone. The text disappears
from both screens at once and is erased within a week. Personal blocks are not consulted here (and the screens say so):
an answer that depended on one would tell the person who blocks who they are talking to.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from . import advisers, crypto, timing
from . import service as s
from .models import Adviser, Conversation, EarMessage, EarRequest, Offer, Thanks
from .texts import FRAMING, crisis_text

COLOURS = ("Amber", "Blue", "Copper", "Coral", "Golden", "Green", "Grey", "Indigo", "Ivory", "Olive", "Silver", "Violet")
THINGS = ("Anchor", "Birch", "Bridge", "Candle", "Cedar", "Comet", "Harbour", "Lantern", "Maple", "Meadow", "Pebble",
          "River", "Sail", "Stone", "Tide", "Willow")


def _pid() -> str:
    return "p_" + secrets.token_hex(8)


def one_time_name() -> str:
    """A name for one conversation only, linked to nothing else on Agora."""
    return f"{secrets.choice(COLOURS)} {secrets.choice(THINGS)} {secrets.randbelow(90) + 10}"


def _requester_face(db: Session, req: EarRequest) -> dict[str, Any]:
    face = advisers.persona(db, req.requester_id) if req.use_pen_name else None
    return face or {"pen_name": one_time_name(), "badges": []}


def respond_offer(db: Session, user_id: str, offer_id: str, accept: bool) -> dict[str, Any]:
    off, req = s.live_offer(db, user_id, offer_id)
    if not accept:
        _settle(db, off, "passed")
        s.offer_next(db, req)
        return {"status": "passed"}
    crypto.require_key()
    advisers.check_not_barred(db, user_id)
    # Lock the adviser first: two accepts by one adviser cannot both use the last free place.
    adv = db.execute(select(Adviser).where(Adviser.user_id == user_id).with_for_update()).scalar_one_or_none()
    if adv is None or not advisers.has_capacity(db, adv):
        raise Conflict("you have no capacity left this month")
    face = advisers.require_persona(db, user_id)
    from agora.modules.moderation import api as mod_api

    if not mod_api.is_reachable(db, req.requester_id):
        raise NotFound(s.NOT_FOUND)
    # Exactly one adviser gets the question: the update below succeeds once, and request_id is unique besides.
    won = db.execute(update(EarRequest).where(EarRequest.id == req.id, EarRequest.status == "matching")
                     .values(status="matched").execution_options(synchronize_session=False)).rowcount
    if won != 1:
        raise NotFound(s.NOT_FOUND)
    db.refresh(req)
    _settle(db, off, "accepted")
    basis = advisers.seniority(db, user_id)
    conv = Conversation(request_id=req.id, requester_id=req.requester_id, adviser_id=user_id, requester_pid=_pid(),
                        adviser_pid=_pid(), requester_persona=_requester_face(db, req),
                        adviser_persona={**face, "verified": basis != "self", "basis": advisers.BASIS_TEXT.get(basis, "")},
                        month=advisers.month(), expires_at=utcnow() + timedelta(days=timing.CONVERSATION_DAYS))
    advisers.count_one(db, adv)
    try:
        with db.begin_nested():
            db.add(conv)
    except IntegrityError:
        raise NotFound(s.NOT_FOUND) from None
    db.execute(update(Offer).where(Offer.request_id == req.id, Offer.status == "pending").values(status="withdrawn"))
    nudge(conv, "requester", timing.shown_at(conv.created_at, conv.id))
    db.flush()
    return {"status": "accepted", "conversation_id": conv.id}


def _settle(db: Session, off: Offer, status: str) -> None:
    """Answer a pending offer once, whatever arrives at the same time."""
    done = db.execute(update(Offer).where(Offer.id == off.id, Offer.status == "pending").values(status=status)
                      .execution_options(synchronize_session=False)).rowcount
    if done != 1:
        raise NotFound(s.NOT_FOUND)
    db.refresh(off)


def started(c: Conversation) -> bool:
    """May the asker see it yet? The adviser is in it at once; the asker a little later, like every reply."""
    return timing.shown_at(c.created_at, c.id) <= utcnow()


def conv_for(db: Session, user_id: str, conv_id: str) -> tuple[Conversation, str]:
    c = db.get(Conversation, conv_id)
    if c is None or user_id not in (c.requester_id, c.adviser_id):
        raise NotFound(s.NOT_FOUND)
    if user_id == c.requester_id and not started(c):
        raise NotFound(s.NOT_FOUND)
    if c.status == "open" and timing.aware(c.expires_at) < utcnow():
        end(db, c, at=timing.aware(c.expires_at), erase=True)
    return c, ("requester" if user_id == c.requester_id else "adviser")


def other_side(role: str) -> str:
    return "adviser" if role == "requester" else "requester"


# ---------------------------------------------------------------- notifications (sent by the tick job, later)
def nudge(c: Conversation, role: str, shown: datetime | None = None) -> None:
    """Tell one side something is new: after a random delay, never before it is shown (`shown`), and once until they
    open the conversation."""
    told, read = getattr(c, f"{role}_told_at"), getattr(c, f"{role}_read_at")
    if told is not None and (read is None or timing.aware(read) < timing.aware(told)):
        return
    if getattr(c, f"{role}_nudge_at") is None:
        at = timing.later(timing.NUDGE_DELAY)
        setattr(c, f"{role}_nudge_at", max(at, shown) if shown else at)


def _unread(db: Session, c: Conversation, role: str) -> bool:
    if c.status != "open":
        return False
    read = getattr(c, f"{role}_read_at")
    if read is None:
        return True
    pid, now = (c.adviser_pid if role == "requester" else c.requester_pid), utcnow()
    return any(m.author_pid == pid and timing.aware(read) < at <= now for m, at in _messages(db, c))


def _messages(db: Session, c: Conversation) -> list[tuple[EarMessage, datetime]]:
    """Every message with the moment the other side sees it. A later message never shows before an earlier one."""
    rows = db.execute(select(EarMessage).where(EarMessage.conversation_id == c.id).order_by(EarMessage.created_at)).scalars()
    out: list[tuple[EarMessage, datetime]] = []
    latest: dict[str, datetime] = {}
    for m in rows:
        at = timing.shown_at(m.created_at, m.id)
        latest[m.author_pid] = at = max(at, latest.get(m.author_pid, at))
        out.append((m, at))
    return out


# ---------------------------------------------------------------- views
def _face(c: Conversation, role: str) -> dict[str, Any]:
    pid, face = (c.requester_pid, c.requester_persona) if role == "requester" else (c.adviser_pid, c.adviser_persona)
    return {"pid": pid, "role": role, **face}


def _topics(c: Conversation, role: str, req: EarRequest | None) -> str:
    # The adviser's screen drops the asker's words at the end, so an account that was deleted looks like any other end.
    return req.topics if req and (role == "requester" or c.status == "open") else ""


def my_conversations(db: Session, user_id: str) -> list[dict[str, Any]]:
    rows = db.execute(select(Conversation).where((Conversation.requester_id == user_id) | (Conversation.adviser_id == user_id))
                      .order_by(Conversation.created_at.desc())).scalars().all()
    out = []
    for row in rows:
        if row.requester_id == user_id and not started(row):
            continue
        c, role = conv_for(db, user_id, row.id)
        req = db.get(EarRequest, c.request_id)
        out.append({"id": c.id, "role": role, "pen_name": _face(c, other_side(role))["pen_name"],
                    "topics": _topics(c, role, req), "status": c.status, "ends_on": timing.day(c.expires_at),
                    "unread": _unread(db, c, role)})
    return out


def conversation_view(db: Session, user_id: str, conv_id: str) -> dict[str, Any]:
    c, role = conv_for(db, user_id, conv_id)
    roles = {c.requester_pid: "requester", c.adviser_pid: "adviser"}
    now, me = utcnow(), (c.requester_pid if role == "requester" else c.adviser_pid)
    every = _messages(db, c) if c.status == "open" else []
    msgs = [(m, at > now) for m, at in every if at <= now or m.author_pid == me]
    coming = [at for m, at in every if at > now and m.author_pid != me]
    req = db.get(EarRequest, c.request_id)
    setattr(c, f"{role}_read_at", now)  # never shown to the other side
    setattr(c, f"{role}_nudge_at", min(coming) if coming else None)  # a reply still on its way gets its own notice
    db.flush()
    from .thanks import thanks_view

    # Dates only: times of day would show when the other person is at their desk.
    return {"id": c.id, "you": _face(c, role), "counterpart": _face(c, other_side(role)),
            "topics": _topics(c, role, req),
            "situation": crypto.dec_or_note(req.situation_enc) if req and c.status == "open" else "",
            "status": c.status, "ends_on": timing.day(c.expires_at),
            "erased_on": timing.day(timing.aware(c.closed_at) + timing.CLOSED_GRACE) if c.closed_at else None,
            "thanks": thanks_view(db, c, role), "framing": FRAMING, "crisis": crisis_text(),
            "messages": [{"id": m.id, "author": m.author_pid, "role": roles.get(m.author_pid, "unknown"),
                          "body": crypto.dec_or_note(m.body_enc), "sent_on": timing.day(m.created_at),
                          "on_its_way": waiting} for m, waiting in msgs]}


# ---------------------------------------------------------------- actions
def post_message(db: Session, user_id: str, conv_id: str, body: str) -> dict[str, Any]:
    c, role = conv_for(db, user_id, conv_id)
    if c.status != "open":
        db.flush()
        raise Conflict("conversation closed")
    advisers.check_not_barred(db, user_id)
    body = (body or "").strip()
    if not 1 <= len(body) <= 4000:
        raise BadRequest("message must be 1 to 4000 characters")
    s.check_text(body)
    if not s.rate_ok(db, user_id, "message", 60, 3600):
        raise Conflict("too many messages; slow down")
    pid = c.requester_pid if role == "requester" else c.adviser_pid
    m = EarMessage(conversation_id=c.id, author_pid=pid, body_enc=crypto.enc(body), created_at=utcnow())
    db.add(m)
    setattr(c, f"{role}_read_at", utcnow())
    db.flush()
    nudge(c, other_side(role), timing.shown_at(m.created_at, m.id))
    db.flush()
    return {"id": m.id, "author": pid}


def close(db: Session, user_id: str, conv_id: str, avoid: bool = False) -> None:
    c, _ = conv_for(db, user_id, conv_id)
    if avoid:
        s.avoid(db, c.requester_id, c.adviser_id)
    end(db, c)


def end(db: Session, c: Conversation, at: Any = None, erase: bool = False) -> None:
    """Close for both sides. Nobody can read the text any more; `erase` also deletes it now (else within a week, so a
    report made right after closing can still attach it)."""
    if c.status != "closed":
        c.status, c.closed_at, c.end_after = "closed", at or utcnow(), None
        c.requester_nudge_at = c.adviser_nudge_at = None
    if erase:
        db.execute(delete(EarMessage).where(EarMessage.conversation_id == c.id))
    req = db.get(EarRequest, c.request_id)
    if req is not None and req.status != "closed":
        req.status, req.closed_at = "closed", c.closed_at
    db.flush()


def forget(db: Session, c: Conversation) -> None:
    """Erase a conversation and the question behind it."""
    req = db.get(EarRequest, c.request_id)
    db.execute(delete(EarMessage).where(EarMessage.conversation_id == c.id))
    db.execute(delete(Thanks).where(Thanks.conversation_id == c.id))
    db.delete(c)
    if req is not None:
        db.execute(delete(Offer).where(Offer.request_id == req.id))
        db.delete(req)
    db.flush()
