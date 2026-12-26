"""Offers to do a request: claim, choose, release, withdraw, and the test-payment draft."""
from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound

from . import common, profiles, rules
from .models import PAClaim, PACredit, PARequest, PASubmission

log = logging.getLogger("agora.proam")


def claim(db: Session, rid: str, user_id: str, note: str) -> PAClaim:
    r = common.lock_request(db, rid)
    if r.requester_id == user_id:
        raise BadRequest("you cannot take your own request")
    if not common.may_reach(db, user_id, r.requester_id):
        raise NotFound("request not found")
    if r.status != "open" or common.past(r.deadline):
        raise Conflict("request is not open")
    if r.credit_type == "paid":
        common.require_adult(db, user_id)
    if profiles.profile_of(db, user_id) is None:
        raise BadRequest("create a hobbyist profile first")
    rules.clean_text(note)
    rules.coarse_text(note)
    if db.execute(select(PAClaim.id).where(PAClaim.request_id == r.id, PAClaim.user_id == user_id,
                                           PAClaim.status.in_(common.LIVE_CLAIMS))).first():
        raise Conflict("you already took this request")
    taken = db.scalar(select(func.count()).select_from(PAClaim).where(PAClaim.request_id == r.id,
                                                                      PAClaim.status.in_(common.LIVE_CLAIMS)))
    if taken >= r.max_takers:
        raise Conflict("this request has enough takers")
    common.limit(db, user_id, "claim", 30)
    c = PAClaim(request_id=r.id, user_id=user_id, note=note)
    try:
        with db.begin_nested():
            db.add(c)
            db.flush()
    except IntegrityError as exc:
        raise Conflict("you already took this request") from exc
    common.tell(db, r.requester_id, "proam.claim", r, "A hobbyist offered to help", claim_id=c.id)
    return c


def assign(db: Session, cid: str, user_id: str, accept: bool) -> PAClaim:
    c, r = common.lock_claim(db, cid)
    if r.requester_id != user_id:
        raise NotFound("claim not found")
    if c.status != "pending":
        raise Conflict("claim already handled")
    if accept:
        if r.status != "open" or common.past(r.deadline):
            raise Conflict("this request is not open; move the deadline first")
        if not common.may_reach(db, user_id, c.user_id):
            raise NotFound("claim not found")
        if r.credit_type == "paid":
            common.require_adult(db, user_id)
            common.require_adult(db, c.user_id)
    c.status = "assigned" if accept else "declined"
    if accept and r.credit_type == "paid":
        _draft_payment(db, c, r)
    db.flush()
    common.tell(db, c.user_id, "proam.assigned" if accept else "proam.declined", r,
                "Your offer was " + ("accepted" if accept else "declined"), claim_id=c.id)
    return c


def _draft_payment(db: Session, c: PAClaim, r: PARequest) -> None:
    """A test (sandbox) draft only: nothing is signed, funded or moved. A failure leaves the claim chosen and the
    missing draft visible, so the requester can try again."""
    try:
        with db.begin_nested():
            from agora.modules.escrow import api as escrow

            deal = escrow.create_deal(db, r.requester_id, c.user_id, f"Pro-Am: {r.title}"[:200],
                                      [{"amount_minor": r.pay_amount_minor, "description": "Deliver the requested data",
                                        "condition": "both_sign_off"}], buyer_id=r.requester_id, currency=r.currency)
        c.escrow_deal_id = deal["id"]
    except Exception as exc:  # noqa: BLE001 - escrow off or refusing must not undo the choice
        log.warning("test payment draft not created (%s)", type(exc).__name__)


def retry_payment(db: Session, cid: str, user_id: str) -> PAClaim:
    c, r = common.lock_claim(db, cid)
    if r.requester_id != user_id:
        raise NotFound("claim not found")
    if r.credit_type != "paid" or c.status not in ("assigned", "accepted") or c.escrow_deal_id:
        raise Conflict("there is no missing payment draft here")
    common.require_adult(db, user_id)
    common.require_adult(db, c.user_id)
    _draft_payment(db, c, r)
    if not c.escrow_deal_id:
        raise Conflict("the test payment draft could not be made; test payments may be switched off")
    db.flush()
    return c


def withdraw(db: Session, cid: str, user_id: str) -> PAClaim:
    c, r = common.lock_claim(db, cid)
    if c.user_id != user_id:
        raise NotFound("claim not found")
    if c.status not in ("pending", "assigned"):
        raise Conflict("cannot withdraw now")
    c.status = "withdrawn"
    for s in db.execute(select(PASubmission).where(PASubmission.claim_id == c.id,
                                                   PASubmission.status == "submitted")).scalars():
        s.status, s.metadata_, s.notes, s.links = "withdrawn", {}, "", []
    db.flush()
    if common.may_reach(db, user_id, r.requester_id):
        common.tell(db, r.requester_id, "proam.withdrawn", r, "A hobbyist stepped back from your request")
    return c


def release(db: Session, cid: str, user_id: str) -> PAClaim:
    """The requester frees the place of someone who has gone quiet. Sent work must be answered first."""
    c, r = common.lock_claim(db, cid)
    if r.requester_id != user_id:
        raise NotFound("claim not found")
    if c.status != "assigned":
        raise Conflict("only a chosen helper can be released")
    last = common.latest_submissions(db, [c.id]).get(c.id)
    if last and last.status == "submitted":
        raise Conflict("check what they sent first")
    c.status = "released"
    if common.may_reach(db, user_id, c.user_id):
        common.tell(db, c.user_id, "proam.released", r, "A researcher released you from a request", claim_id=c.id)
    db.flush()
    return c


def mine(db: Session, user_id: str, limit: int = 100, offset: int = 0) -> list[dict]:
    """The amateur's own timeline: what they offered, where it stands and what was answered."""
    claims = db.execute(select(PAClaim).where(PAClaim.user_id == user_id)
                        .order_by(PAClaim.created_at.desc(), PAClaim.id).limit(limit).offset(offset)).scalars().all()
    rids = {c.request_id for c in claims}
    reqs = {r.id: r for r in db.execute(select(PARequest).where(PARequest.id.in_(rids))).scalars()} if rids else {}
    ok = common.reachable_from(db, user_id, [r.requester_id for r in reqs.values()])
    who = common.names(db, ok)
    last = common.latest_submissions(db, [c.id for c in claims])
    recorded = dict(db.execute(select(PACredit.request_id, PACredit.ledger_logged).where(
        PACredit.user_id == user_id, PACredit.request_id.in_(rids))).all()) if rids else {}
    out = []
    for c in claims:
        r, s = reqs.get(c.request_id), last.get(c.id)
        d: dict = {"id": c.id, "request_id": c.request_id, "status": c.status, "escrow_deal_id": c.escrow_deal_id,
                   "note": c.note, "created_at": c.created_at.isoformat(), "available": False,
                   "title": "Request no longer available"}
        if c.status == "accepted":
            d["credit_recorded"] = bool(recorded.get(c.request_id))
        if s:
            d["submission"] = {"id": s.id, "status": s.status, "review_note": s.review_note, "metadata": s.metadata_,
                               "notes": s.notes, "links": s.links, "created_at": s.created_at.isoformat()}
        if r and r.requester_id in ok:
            again = common.resubmit_until(s)
            late = common.past(r.deadline) and (again is None or common.past(again))
            readable = r.status not in ("pending_review", "blocked") or c.status in ("assigned", "accepted")
            d.update(available=readable, title=r.title if readable else d["title"], request_status=r.status,
                     requester_id=r.requester_id, requester_name=who.get(r.requester_id, "Former member"),
                     deadline=common.aware(r.deadline).isoformat() if r.deadline else None,  # type: ignore[union-attr]
                     credit_type=r.credit_type, pay_amount_minor=r.pay_amount_minor, currency=r.currency,
                     resubmit_until=again.isoformat() if again else None,
                     can_submit=c.status == "assigned" and not late and (s is None or s.status != "submitted"))
        out.append(d)
    return out


def for_request(db: Session, r: PARequest, limit: int = 100, offset: int = 0) -> list[dict]:
    """The requester's list of offers. Someone blocked either way only shows when their work is here to be seen."""
    claims = db.execute(select(PAClaim).where(PAClaim.request_id == r.id)
                        .order_by(PAClaim.created_at, PAClaim.id).limit(limit).offset(offset)).scalars().all()
    ok = common.reachable_from(db, r.requester_id, [c.user_id for c in claims])
    last = common.latest_submissions(db, [c.id for c in claims])
    profs = common.profiles_by_user(db, ok)
    who = common.names(db, ok)
    out = []
    for c in claims:
        seen = c.user_id in ok
        if not seen and c.id not in last:
            continue
        p = profs.get(c.user_id)
        out.append({"id": c.id, "user_id": c.user_id if seen else None, "display_name": who.get(c.user_id, "Unavailable member"),
                    "status": c.status, "note": c.note if seen else "", "tier": p.tier if p else None,
                    "region": p.region if p else "", "equipment": [e.get("kind") for e in p.equipment] if p else [],
                    "escrow_deal_id": c.escrow_deal_id, "created_at": c.created_at.isoformat()})
    return out

