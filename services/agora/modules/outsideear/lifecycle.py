"""Everything that happens on its own: deliveries, expiry, erasure, key rotation, and accounts that go away."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from cryptography.fernet import InvalidToken
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.notify import notify
from agora.jobs import each_item

from . import advisers, crypto, timing
from . import conversations as conv
from . import service as s
from .models import Adviser, Avoid, Bar, Conversation, EarMessage, EarReport, EarRequest, Offer, Thanks

log = logging.getLogger("agora.outsideear")
# One kind and one title for every event and both sides: a notification list or a lock screen says neither what
# happened nor whether this person asks or advises.
KIND = "outsideear.update"
TITLE = "You have a private update"
FORMER = "Former member"


def _ids(db: Session, model: Any, *where: Any) -> list[str]:
    return list(db.execute(select(model.id).where(*where)).scalars())


# ---------------------------------------------------------------- jobs
def tick(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Every few minutes: deliver offers and notifications whose random delay is over, move silent offers on."""
    now = now or utcnow()
    done = {"offers": 0, "expired": 0, "nudges": 0, "ended": 0}
    for oid in _ids(db, Offer, Offer.status == "pending", Offer.expires_at <= now):
        with each_item(db, "outsideear offer expiry"):
            off = db.get(Offer, oid)
            if off is not None and off.status == "pending":
                off.status = "expired"
                db.flush()
                req = db.get(EarRequest, off.request_id)
                if req is not None:
                    s.offer_next(db, req)
                done["expired"] += 1
    for oid in _ids(db, Offer, Offer.status == "pending", Offer.told.is_(False), Offer.visible_at <= now):
        with each_item(db, "outsideear offer delivery"):
            off = db.get(Offer, oid)
            if off is not None and off.status == "pending" and not off.told:
                off.told = True
                notify(db, off.adviser_id, KIND, TITLE)
                done["offers"] += 1
    for cid in _ids(db, Conversation, Conversation.status == "open", Conversation.end_after <= now):
        with each_item(db, "outsideear conversation end"):
            c = db.get(Conversation, cid)
            if c is not None:
                conv.end(db, c)
                done["ended"] += 1
    due = or_(Conversation.requester_nudge_at <= now, Conversation.adviser_nudge_at <= now)
    for cid in _ids(db, Conversation, due):
        with each_item(db, "outsideear notification"):
            c = db.get(Conversation, cid)
            for role, uid in (("requester", c.requester_id), ("adviser", c.adviser_id)) if c is not None else ():
                at = getattr(c, f"{role}_nudge_at")
                if at is not None and timing.aware(at) <= now:
                    setattr(c, f"{role}_nudge_at", None)
                    setattr(c, f"{role}_told_at", now)
                    if uid:
                        notify(db, uid, KIND, TITLE)
                        done["nudges"] += 1
    return done


def keep_looking(db: Session) -> int:
    """Hourly: questions with fewer than three waiting advisers look again (new advisers may have joined)."""
    made = 0
    for rid in _ids(db, EarRequest, EarRequest.status.in_(("matching", "no_match")), EarRequest.search_until > utcnow()):
        with each_item(db, "outsideear search"):
            req = db.get(EarRequest, rid)
            if req is not None:
                made += s.offer_next(db, req)
    return made


def purge_expired(db: Session) -> int:
    """Daily. Erases the text of expired conversations at once, and everything about a question (text, people to avoid,
    offers, conversation, notifications) a week after it ended. Needs no key. Returns how many things it erased."""
    now, n = utcnow(), 0
    old = now - timing.CLOSED_GRACE
    for cid in _ids(db, Conversation, Conversation.expires_at < now):
        with each_item(db, "outsideear conversation expiry"):
            c = db.get(Conversation, cid)
            if c is not None:
                n += db.execute(select(EarMessage.id).where(EarMessage.conversation_id == cid).limit(1)).first() is not None
                conv.end(db, c, at=timing.aware(c.expires_at), erase=True)
    for cid in _ids(db, Conversation, Conversation.status == "closed",
                    or_(Conversation.closed_at < old, Conversation.closed_at.is_(None) & (Conversation.expires_at < old))):
        with each_item(db, "outsideear conversation erasure"):
            c = db.get(Conversation, cid)
            if c is not None:
                people = (c.requester_id, c.adviser_id)
                conv.forget(db, c)
                _forget_notifications(db, people)
                n += 1
    for rid in _ids(db, EarRequest, or_(EarRequest.closed_at < old, EarRequest.search_until < old - timing.OFFER_LIFE),
                    EarRequest.id.not_in(select(Conversation.request_id))):
        with each_item(db, "outsideear question erasure"):
            req = db.get(EarRequest, rid)
            if req is not None:
                people = (req.requester_id, *db.execute(select(Offer.adviser_id).where(Offer.request_id == rid)).scalars())
                _delete_request(db, req)
                _forget_notifications(db, people)
                n += 1
    db.execute(delete(EarReport).where(or_(EarReport.created_at < now - timing.REPORT_LIFE,
                                           EarReport.resolved_at < now - timing.REPORT_DONE_LIFE)))
    db.execute(delete(Avoid).where(Avoid.created_at < now - timing.AVOID_LIFE))
    db.flush()
    return n


def _delete_request(db: Session, req: EarRequest) -> None:
    db.execute(delete(Offer).where(Offer.request_id == req.id))
    db.delete(req)
    db.flush()


def _forget_notifications(db: Session, user_ids: Any) -> None:
    """Take old "private update" notices away from people with nothing left here."""
    from agora.modules.notifications import api as notif_api

    for uid in {u for u in user_ids if u}:
        busy = (_ids(db, Conversation, (Conversation.requester_id == uid) | (Conversation.adviser_id == uid))
                or _ids(db, EarRequest, EarRequest.requester_id == uid)
                or _ids(db, Offer, Offer.adviser_id == uid, Offer.status == "pending"))
        if not busy:
            notif_api.delete_items(db, uid, KIND)


ENCRYPTED: tuple[tuple[Any, tuple[str, ...]], ...] = (
    (EarRequest, ("situation_enc", "named_parties_enc")), (EarMessage, ("body_enc",)), (Thanks, ("text_enc",)),
    (EarReport, ("reported_user_enc", "note_enc", "evidence_enc")))


def rotate_keys(db: Session) -> int:
    """Daily: re-encrypt text written with an older key. Once this returns 0, the old key can be removed."""
    n = 0
    for model, columns in ENCRYPTED:
        for rid in _ids(db, model):
            row = db.get(model, rid)
            stale = [c for c in columns if row is not None and crypto.needs_rotation(getattr(row, c))]
            if not stale:
                continue
            with each_item(db, "outsideear key rotation"):
                for c in stale:
                    try:
                        setattr(row, c, crypto.enc(crypto.dec(getattr(row, c))))
                        n += 1
                    except InvalidToken:
                        log.warning("outsideear: a stored text was written with a key that is no longer configured")
    db.flush()
    return n


# ---------------------------------------------------------------- accounts
def stand_down(db: Session, user_id: str, now: bool = False) -> None:
    """The account is suspended, paused or removed from Outside Ear."""
    adv = advisers.mine(db, user_id)
    if adv is not None:
        adv.active = False
        db.flush()
    advisers.drop_offers(db, user_id)
    for rid in _ids(db, EarRequest, EarRequest.requester_id == user_id, EarRequest.status.in_(("matching", "no_match"))):
        s.end_request(db, db.get(EarRequest, rid))
    mine = (Conversation.requester_id == user_id) | (Conversation.adviser_id == user_id)
    for cid in _ids(db, Conversation, mine, Conversation.status == "open"):
        c = db.get(Conversation, cid)
        if now:
            conv.end(db, c)
        elif c.end_after is None:  # at a random later moment, so it does not coincide with the account going away
            c.end_after = timing.later(timing.END_DELAY)
    db.flush()


def delete_for_user(db: Session, user_id: str) -> None:
    """Erase everything this person wrote and every link to them. The other side keeps an empty, closed conversation
    without any id of this person until the weekly erasure, exactly as after an ordinary close."""
    stand_down(db, user_id, now=True)
    for cid in _ids(db, Conversation, (Conversation.requester_id == user_id) | (Conversation.adviser_id == user_id)):
        c = db.get(Conversation, cid)
        role = "requester" if c.requester_id == user_id else "adviser"
        req = db.get(EarRequest, c.request_id)
        db.execute(delete(EarMessage).where(EarMessage.conversation_id == cid, EarMessage.author_pid == getattr(c, f"{role}_pid")))
        if role == "requester":
            db.execute(delete(Thanks).where(Thanks.conversation_id == cid))
            if req is not None:
                if req.use_pen_name:
                    c.requester_persona = {"pen_name": FORMER, "badges": []}
                req.requester_id, req.topics, req.situation_enc, req.named_parties_enc = "", "", "", ""
        else:
            db.execute(update(Thanks).where(Thanks.conversation_id == cid).values(adviser_id=""))
            c.adviser_persona = {"pen_name": FORMER, "badges": []}
        setattr(c, f"{role}_id", "")
        setattr(c, f"{role}_nudge_at", None)
        if not c.requester_id and not c.adviser_id:
            conv.forget(db, c)
    for rid in _ids(db, EarRequest, EarRequest.requester_id == user_id):
        _delete_request(db, db.get(EarRequest, rid))
    db.execute(delete(Offer).where(Offer.adviser_id == user_id))
    db.execute(delete(Adviser).where(Adviser.user_id == user_id))
    db.execute(delete(Bar).where(Bar.user_id == user_id))
    db.flush()
