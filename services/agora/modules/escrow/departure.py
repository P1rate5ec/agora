"""A member leaves Agora. Deal records stay (financial records); the member's own words go, deals nobody paid for end,
and in paid deals the other side is told what it can do."""
from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import arbiter, payout, service
from .base import already_done, milestones, record, role_of, tell
from .models import EscrowDeal, EscrowDispute, EscrowDisputeNote, EscrowEvent

GONE = "[deleted]"
OPEN = ("funding_held", "funded", "in_progress", "disputed", "settling")


def leave(db: Session, user_id: str) -> None:
    _scrub(db, user_id)
    ids = list(db.scalars(select(EscrowDeal.id).where(
        or_(EscrowDeal.buyer_id == user_id, EscrowDeal.seller_id == user_id, EscrowDeal.arbiter_id == user_id),
        EscrowDeal.state.in_(("draft", "proposed", "accepted", *OPEN))).order_by(EscrowDeal.id)))
    for deal_id in ids:
        deal = payout.lock_deal(db, deal_id)
        party = user_id == deal.seller_id or (user_id == deal.buyer_id and not deal.buyer_group_id)
        arb = (deal.meta or {}).get("arbiter") or {}
        if party and deal.state in ("draft", "proposed", "accepted"):
            service._cancel(db, deal, None, "one side left Agora")
        elif party:
            if already_done(db, deal.id, f"party_left:{user_id}"[:128]):
                continue  # the event was delivered twice
            record(db, deal, None, "party_left", None, idem_key=f"party_left:{user_id}"[:128],
                   role="seller" if user_id == deal.seller_id else "buyer")
            tell(db, deal, ("buyer", "seller"), "escrow_party_left",
                 "The other side of a deal left Agora: open a dispute or wait for the time limits", but=user_id)
        elif arb.get("user_id") == user_id and arb.get("status") in ("nominated", "accepted") \
                and deal.state in ("draft", "proposed", "accepted"):
            arbiter._decline(db, deal, arb, None)
    db.flush()


def _scrub(db: Session, user_id: str) -> None:
    for d in db.scalars(select(EscrowDispute).where(EscrowDispute.opened_by == user_id)):
        d.statement = GONE
    for n in db.scalars(select(EscrowDisputeNote).where(EscrowDisputeNote.author_id == user_id)):
        n.text = GONE
    for ev in db.scalars(select(EscrowEvent).where(EscrowEvent.actor_id == user_id,
                                                   EscrowEvent.action.in_(("cancelled", "funding_reviewed")))):
        ev.data = {k: (GONE if k in ("reason", "note") and v else v) for k, v in (ev.data or {}).items()}
    for d in db.scalars(select(EscrowDeal).where(or_(EscrowDeal.created_by == user_id, EscrowDeal.seller_id == user_id,
                                                     EscrowDeal.buyer_id == user_id))):
        if d.created_by == user_id and d.description:
            d.description = GONE
        offer = (d.meta or {}).get("settle_offer")
        if offer and offer.get("by") == user_id:
            d.meta = {**d.meta, "settle_offer": None}
        role = role_of(db, d, user_id)
        for ms in milestones(db, d.id):
            ev = dict(ms.evidence or {})
            if role == "seller" and ev.get("note"):
                ev["note"] = GONE
            if role == "buyer" and ev.get("changes"):
                ev["changes"] = [{**c, "note": GONE} for c in ev["changes"]]
            if ev != (ms.evidence or {}):
                ms.evidence = ev
    db.flush()
