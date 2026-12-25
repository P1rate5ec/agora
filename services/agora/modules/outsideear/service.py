"""Outside Ear: questions and arm's-length matching.

What an adviser can observe never depends on who is asking: every check on the pair (ties, blocks, contact rules) runs
once, when an offer is made. Nothing the adviser does later (blocking someone, joining a group) changes an answer.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
from datetime import timedelta
from typing import Any

from cryptography.fernet import InvalidToken
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.models import User

from . import advisers, crypto, timing
from .advisers import NOT_FOUND
from .models import Adviser, Avoid, Conversation, EarRequest, Offer
from .texts import FRAMING, crisis_text
from .ties import Named, TieInfo, excluded, resolve_named

log = logging.getLogger("agora.outsideear")
OFFERS_PER_ROUND = 3  # advisers reading a question at the same time
MAX_OFFERS = 9  # and over its whole life


def check_text(text: str) -> None:
    from agora.modules.moderation import api as mod_api

    ok = mod_api.check_text(text)[0]
    if not ok:
        raise BadRequest("text was not accepted by the content filter; please rephrase")


def rate_ok(db: Session, user_id: str, action: str, limit: int, per: int) -> bool:
    from agora.modules.moderation import api as mod_api

    return mod_api.allow_action(db, user_id, f"outsideear.{action}", limit, per)


ASK_LIMIT, ASK_WINDOW = 3, timedelta(days=7)


def _count_question(db: Session, user_id: str) -> None:
    """Three questions a week. Counted from the questions themselves (kept at least a week); the shared rate limiter
    takes the per-person lock and holds the daily part."""
    ok = rate_ok(db, user_id, "request", ASK_LIMIT, 86400)
    week = db.execute(select(func.count()).select_from(EarRequest).where(
        EarRequest.requester_id == user_id, EarRequest.created_at > utcnow() - ASK_WINDOW)).scalar_one()
    if not ok or week >= ASK_LIMIT:
        raise Conflict("you can ask three questions a week; please try again later")


def _tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"\w+", (s or "").casefold()) if len(t) > 2 and t not in {"and", "the", "for", "with"}}


# ---------------------------------------------------------------- asking
def create_request(db: Session, user_id: str, situation: str, topics: str, named_parties: list[str],
                   named_people: list[str] | None = None, verified_only: bool = True,
                   use_pen_name: bool = False) -> EarRequest:
    crypto.require_key()
    advisers.check_not_barred(db, user_id)
    if use_pen_name:
        advisers.require_persona(db, user_id)
    situation = (situation or "").strip()
    if not 20 <= len(situation) <= 4000 or not topics.strip():
        raise BadRequest("describe the situation (20 to 4000 characters) and the topics")
    check_text(situation)
    check_text(topics)
    _count_question(db, user_id)
    parties = [p.strip()[:200] for p in named_parties if p and p.strip()][:20]
    people = list(dict.fromkeys(p for p in (named_people or []) if p and p != user_id))[:20]
    return _save(db, user_id, topics.strip()[:500], situation, {"text": parties, "people": people}, verified_only, use_pen_name)


def _save(db: Session, user_id: str, topics: str, situation: str, named: dict[str, list[str]], verified_only: bool,
          use_pen_name: bool) -> EarRequest:
    req = EarRequest(requester_id=user_id, topics=topics, situation_enc=crypto.enc(situation),
                     named_parties_enc=crypto.enc_json(named), verified_only=verified_only, use_pen_name=use_pen_name,
                     search_until=utcnow() + timing.SEARCH_LIFE)
    db.add(req)
    db.flush()
    offer_next(db, req)
    return req


def named_of(req: EarRequest) -> dict[str, list[str]]:
    raw = crypto.dec(req.named_parties_enc) if req.named_parties_enc else ""
    data = json.loads(raw) if raw else []
    if isinstance(data, list):  # rows written before people could be picked by name
        return {"text": data, "people": []}
    return {"text": list(data.get("text") or []), "people": list(data.get("people") or [])}


# ---------------------------------------------------------------- matching
def _scores(db: Session, req: EarRequest, pool: dict[str, Adviser]) -> dict[str, float]:
    # Everyone in the pool may be asked, best fit first; equal fits in random order.
    scores = {uid: secrets.randbelow(1000) / 1_000_000 for uid in pool}
    try:
        from agora.modules.matching import api as matching_api

        for hit in matching_api.search_people(db, req.topics, exclude_user_ids=[req.requester_id], limit=100):
            if hit["user_id"] in pool:
                scores[hit["user_id"]] += float(hit.get("score") or 0)
    except Exception:  # noqa: BLE001 - ranking only
        log.debug("outsideear: matching unavailable, topic overlap only")
    want = _tokens(req.topics)
    for uid, adv in pool.items():
        scores[uid] += len(want & _tokens(" ".join(adv.topics)))
    return scores


def _named(db: Session, req: EarRequest) -> Named:
    from agora.modules.moderation import api as mod_api

    n = named_of(req)
    # Someone the requester blocked is someone to stay clear of, along with everyone tied to them.
    people = [*n["people"], *mod_api.blocked_ids(db, req.requester_id)]
    return resolve_named(db, n["text"], people, crypto.dec(req.situation_enc))


def _avoided(db: Session, a: str, b: str) -> bool:
    return db.execute(select(Avoid.id).where(Avoid.pair_tag.in_(crypto.pair_tags(a, b)))).first() is not None


def avoid(db: Session, a: str, b: str) -> None:
    if not _avoided(db, a, b):
        db.add(Avoid(pair_tag=crypto.pair_tags(a, b)[0]))
        db.flush()


def eligible_advisers(db: Session, req: EarRequest) -> list[str]:
    """Advisers who may be offered this question, best first. The only place where the pair is looked at."""
    from agora.modules.moderation import api as mod_api

    already = set(db.execute(select(Offer.adviser_id).where(Offer.request_id == req.id)).scalars())
    pool = {a.user_id: a for a in db.execute(select(Adviser).where(Adviser.active.is_(True))).scalars()
            if a.user_id != req.requester_id and a.user_id not in already}
    if not pool:
        return []
    scores, named, ties = _scores(db, req, pool), _named(db, req), TieInfo(db)
    out = []
    for uid in sorted(scores, key=lambda u: -scores[u]):
        user = db.get(User, uid)
        if user is None or user.is_agent or not advisers.may_take_offer(db, pool[uid]) or advisers.persona(db, uid) is None:
            continue
        level = advisers.seniority(db, uid)
        if level == "none" or (req.verified_only and level == "self"):
            continue
        if not mod_api.may_reach(db, uid, req.requester_id) or _avoided(db, uid, req.requester_id):
            continue
        if not excluded(db, ties, uid, req.requester_id, named):
            out.append(uid)
    return out


def offer_next(db: Session, req: EarRequest) -> int:
    """Bring the question back to three waiting advisers (nine over its life). Safe to call at any time."""
    db.execute(select(EarRequest.id).where(EarRequest.id == req.id).with_for_update())
    db.refresh(req)
    if req.status not in ("matching", "no_match"):
        return 0
    now = utcnow()
    over = req.search_until is not None and timing.aware(req.search_until) <= now
    states = list(db.execute(select(Offer.status).where(Offer.request_id == req.id)).scalars())
    live = states.count("pending")
    room = min(OFFERS_PER_ROUND - live, MAX_OFFERS - len(states))
    try:
        picks = eligible_advisers(db, req)[:room] if room > 0 and not over else []
    except (InvalidToken, crypto.KeyMissing):  # nobody can be matched safely without knowing whom to keep out
        log.warning("outsideear: a question could not be read for matching (key missing or changed)")
        picks = []
    made = 0
    for uid in picks:
        at = timing.later(timing.OFFER_DELAY, now)
        try:
            with db.begin_nested():
                db.add(Offer(request_id=req.id, adviser_id=uid, visible_at=at, expires_at=at + timing.OFFER_LIFE))
            made += 1
        except IntegrityError:  # another worker offered it to them at the same moment
            continue
    req.status = "matching" if live + made else "no_match"
    db.flush()
    return made


# ---------------------------------------------------------------- the requester's side
def get_own_request(db: Session, user_id: str, request_id: str, lock: bool = False) -> EarRequest:
    req = db.get(EarRequest, request_id, with_for_update=lock, populate_existing=lock)
    if req is None or req.requester_id != user_id:
        raise NotFound(NOT_FOUND)
    return req


def request_view(db: Session, req: EarRequest) -> dict[str, Any]:
    row = db.execute(select(Conversation).where(Conversation.request_id == req.id)).scalar_one_or_none()
    # Someone accepted a moment ago: shown with a delay, so that it does not say when they were here.
    conv = row.id if row is not None and timing.shown_at(row.created_at, row.id) <= utcnow() else None
    searching = req.search_until is not None and timing.aware(req.search_until) > utcnow()
    # Never the named parties, never how many advisers were offered or passed, and while the search runs, not that
    # nobody fits right now either (that would say something about who the advisers are).
    status = "matching" if (req.status == "no_match" and searching) or (req.status == "matched" and conv is None) else req.status
    return {"id": req.id, "topics": req.topics, "situation": crypto.dec_or_note(req.situation_enc), "status": status,
            "conversation_id": conv, "asked_on": timing.day(req.created_at),
            "search_until": timing.day(req.search_until) if status == "matching" else None,
            "erased_on": timing.day(timing.aware(req.closed_at) + timing.CLOSED_GRACE) if req.closed_at else None,
            "can_ask_again": status in ("closed", "no_match"), "shows_pen_name": req.use_pen_name,
            "framing": FRAMING, "crisis": crisis_text()}


def my_requests(db: Session, user_id: str) -> list[dict[str, Any]]:
    rows = db.execute(select(EarRequest).where(EarRequest.requester_id == user_id)
                      .order_by(EarRequest.created_at.desc())).scalars().all()
    return [request_view(db, r) for r in rows]


def close_request(db: Session, user_id: str, request_id: str) -> None:
    req = get_own_request(db, user_id, request_id, lock=True)  # an adviser may be accepting it at this moment
    conv = db.execute(select(Conversation).where(Conversation.request_id == req.id)).scalar_one_or_none()
    if conv is not None:
        from .conversations import end

        end(db, conv)
    end_request(db, req)


def end_request(db: Session, req: EarRequest) -> None:
    db.execute(update(Offer).where(Offer.request_id == req.id, Offer.status == "pending").values(status="withdrawn"))
    if req.status != "closed":
        req.status, req.closed_at = "closed", utcnow()
    db.flush()


def ask_again(db: Session, user_id: str, request_id: str) -> EarRequest:
    """Same question, new advisers: whoever saw it before is not asked again."""
    crypto.require_key()
    old = get_own_request(db, user_id, request_id, lock=True)
    advisers.check_not_barred(db, user_id)
    if not request_view(db, old)["can_ask_again"]:
        raise Conflict("this question is still open")
    try:
        situation, named = crypto.dec(old.situation_enc), named_of(old)
    except InvalidToken:
        raise Conflict("this question can no longer be read; please write it again") from None
    _count_question(db, user_id)
    same = [r.id for r in db.execute(select(EarRequest).where(EarRequest.requester_id == user_id)).scalars()
            if r.id == old.id or crypto.dec_or_note(r.situation_enc) == situation]
    for uid in set(db.execute(select(Offer.adviser_id).where(Offer.request_id.in_(same))).scalars()):
        avoid(db, uid, user_id)
    end_request(db, old)
    return _save(db, user_id, old.topics, situation, named, old.verified_only, old.use_pen_name)


# ---------------------------------------------------------------- the adviser's side
def is_visible(off: Offer) -> bool:
    now = utcnow()
    return (off.status == "pending" and (off.visible_at is None or timing.aware(off.visible_at) <= now)
            and (off.expires_at is None or timing.aware(off.expires_at) > now))


def live_offer(db: Session, user_id: str, offer_id: str) -> tuple[Offer, EarRequest]:
    off = db.get(Offer, offer_id)
    req = db.get(EarRequest, off.request_id) if off is not None else None
    if off is None or req is None or off.adviser_id != user_id or not is_visible(off) or req.status != "matching":
        raise NotFound(NOT_FOUND)
    return off, req


def offers_for(db: Session, user_id: str) -> list[dict[str, Any]]:
    rows = db.execute(select(Offer).where(Offer.adviser_id == user_id, Offer.status == "pending")
                      .order_by(Offer.id)).scalars().all()  # ids are random: the order says nothing about time
    out = []
    for off in rows:
        req = db.get(EarRequest, off.request_id)
        if req is None or req.status != "matching" or not is_visible(off):
            continue
        # Anonymised: no name of any kind, no ids of the asker or the question, no named parties, no time of asking.
        out.append({"offer_id": off.id, "topics": req.topics, "situation": crypto.dec_or_note(req.situation_enc),
                    "answer_by": timing.day(off.expires_at), "framing": FRAMING})
    return out
