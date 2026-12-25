"""What escrow staff have to decide: held fundings, open disputes, payouts that stopped. Read-only.

The lists hold ids, states and amounts only. A dispute's statement (written by a party for whoever decides it) is
returned by `dispute_detail` alone, which the router records in the staff audit log each time."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import Forbidden, NotFound

from . import disputes, divide, payout, returns, service, views
from .models import EscrowDeal, EscrowDispute, EscrowEvent, EscrowMilestone, EscrowReturn

LIMIT = 100


def refuse_party(db: Session, deal: EscrowDeal, user_id: str) -> None:
    """Staff never decide a deal they are part of: as buyer, seller, named arbiter or an admin of the buying group."""
    if service.role_of(db, deal, user_id) is not None or user_id in (deal.created_by, deal.arbiter_id):
        raise Forbidden("you are part of this deal; a different staff member must decide it")


def deal_of_dispute(db: Session, dispute_id: str) -> EscrowDeal:
    deal = db.scalar(select(EscrowDeal).where(EscrowDeal.dispute_id == dispute_id))
    if deal is None:
        raise NotFound("dispute not found")
    return deal


def _iso(dt: datetime | None) -> str | None:
    return None if dt is None else (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat()


def _last(db: Session, deal_id: str, action: str) -> EscrowEvent | None:
    return db.scalars(select(EscrowEvent).where(EscrowEvent.deal_id == deal_id, EscrowEvent.action == action)
                      .order_by(EscrowEvent.created_at.desc()).limit(1)).first()


def _head(db: Session, deal: EscrowDeal, viewer_id: str) -> dict[str, Any]:
    part = service.role_of(db, deal, viewer_id) is not None or viewer_id in (deal.created_by, deal.arbiter_id)
    return {"deal_id": deal.id, "rail": deal.rail, "currency": deal.currency, "total_minor": deal.total_minor,
            "fee_bps": deal.fee_bps, "buyer_id": deal.buyer_id, "seller_id": deal.seller_id, "you_are_part": part,
            "people": views.people(db, deal)}


def _held(db: Session, deal: EscrowDeal, viewer_id: str) -> dict[str, Any]:
    evt = _last(db, deal.id, "funding_held")
    data = evt.data if evt else {}
    return {**_head(db, deal, viewer_id), "problems": list(data.get("problems") or []),
            "received_minor": data.get("amount_minor"), "received_currency": data.get("currency"),
            "held_at": _iso(evt.created_at) if evt else None}


def _dispute(db: Session, deal: EscrowDeal, viewer_id: str) -> dict[str, Any]:
    local = db.get(EscrowDispute, deal.dispute_id) if deal.dispute_id else None
    opened = _last(db, deal.id, "disputed")
    asked = _last(db, deal.id, "resolution_needs_split")
    needs = asked is not None and (asked.data or {}).get("dispute_id") == deal.dispute_id
    via = (opened.data or {}).get("via") if opened else None
    waits = via == "arbiter" and disputes.arbiter_decides(db, deal)
    if via == "arbiter" and ((deal.meta or {}).get("arbiter") or {}).get("status") != "accepted":
        via = "local"  # the arbiter stepped down: staff decide
    return {**_head(db, deal, viewer_id), "dispute_id": deal.dispute_id,
            "via": via or ("local" if local else "governance"), "local": local is not None,
            "mediator_id": local.mediator_id if local else None, "needs_split": needs,
            "undecided_minor": divide.open_minor(db, deal), "arbiter_waits": waits,
            "decide_by": _iso(disputes.decide_by(db, deal)) if via == "arbiter" else None,
            "opened_at": _iso(opened.created_at) if opened else None}


def _payouts(db: Session, viewer_id: str) -> list[dict[str, Any]]:
    out = []
    rows = db.execute(select(EscrowMilestone, EscrowDeal).join(EscrowDeal, EscrowDeal.id == EscrowMilestone.deal_id)
                      .where(EscrowMilestone.state.in_(("payout_failed", "releasing")))
                      .order_by(EscrowMilestone.updated_at)).all()
    for ms, deal in rows:
        plan = ms.payout or {}
        if ms.state == "releasing" and not plan.get("escalated"):
            continue  # still on its way: the worker drives it
        moves = [{"op": r.op, "amount_minor": r.amount_minor, "status": r.status, "attempt": r.attempt}
                 for r in payout.rows_of(db, ms.id) if r.status not in ("paid", "retried")]
        out.append({**_head(db, deal, viewer_id), "milestone_id": ms.id, "position": ms.position,
                    "amount_minor": ms.amount_minor, "state": ms.state, "escalated": bool(plan.get("escalated")),
                    "moves": moves, "since": _iso(ms.updated_at)})
    return out[:LIMIT]


def _refund(db: Session, row: EscrowReturn, deal: EscrowDeal, viewer_id: str) -> dict[str, Any]:
    return {**_head(db, deal, viewer_id), "refund_id": row.id, "amount_minor": row.amount_minor, "currency": row.currency,
            "attempt": row.attempt, "since": _iso(row.updated_at)}


def queue(db: Session, viewer_id: str) -> dict[str, Any]:
    def deals(state: str) -> list[EscrowDeal]:
        return list(db.scalars(select(EscrowDeal).where(EscrowDeal.state == state).order_by(EscrowDeal.updated_at)
                               .limit(LIMIT)))

    return {"held": [_held(db, d, viewer_id) for d in deals("funding_held")],
            "disputes": [_dispute(db, d, viewer_id) for d in deals("disputed")], "payouts": _payouts(db, viewer_id),
            "refunds": [_refund(db, r, d, viewer_id) for r, d in returns.failed(db, LIMIT)]}


def mediator_cases(db: Session, user_id: str) -> list[dict[str, Any]]:
    """Open disputes this member was named to decide (named arbiters use the deal card instead)."""
    rows = db.execute(select(EscrowDispute, EscrowDeal).join(EscrowDeal, EscrowDeal.dispute_id == EscrowDispute.id)
                      .where(EscrowDispute.mediator_id == user_id, EscrowDispute.status == "open",
                             EscrowDeal.state == "disputed").order_by(EscrowDispute.created_at)).all()
    return [dispute_detail(db, d.id, user_id) for d, deal in rows
            if deal.arbiter_id != user_id and service.role_of(db, deal, user_id) is None and deal.created_by != user_id]


def dispute_detail(db: Session, dispute_id: str, viewer_id: str) -> dict[str, Any]:
    deal = deal_of_dispute(db, dispute_id)
    refuse_party(db, deal, viewer_id)
    local = db.get(EscrowDispute, dispute_id)
    return {**_dispute(db, deal, viewer_id), "title": deal.title,
            "statement": local.statement if local else None, "opened_by": local.opened_by if local else None,
            "notes": disputes.notes(db, deal, viewer_id),
            "deliverable": ((deal.meta or {}).get("card") or {}).get("deliverable") or deal.description,
            "milestones": [{"position": m.position, "description": m.description, "amount_minor": m.amount_minor,
                            "state": m.state, "delivery_note": (m.evidence or {}).get("note") or "",
                            "files": (m.evidence or {}).get("sha256") or []} for m in service.milestones(db, deal.id)]}
