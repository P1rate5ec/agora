"""Staff routes of the escrow flow (mounted by router.py): the queue, mediators, splits and held fundings.

Every route needs a person with a staff role, refuses staff who are part of the deal, and writes the staff audit log."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.db import get_db
from agora.modules.staffaudit import api as staffaudit

from . import fees, returns, service, settlement, staffqueue, webhooks
from .models import EscrowDispute

router = APIRouter()
Moderator = Annotated[Principal, Depends(staffaudit.staff_human)]
Admin = Annotated[Principal, Depends(staffaudit.admin_human)]
DB = Annotated[Session, Depends(get_db)]


class StaffReasonIn(BaseModel):
    reason: str = Field(default="", max_length=500)  # kept in the staff audit log


class MediatorIn(StaffReasonIn):
    mediator_id: str = Field(min_length=1, max_length=64)


class ResolutionIn(StaffReasonIn):
    buyer_bps: int = Field(ge=0, le=10_000)
    seller_bps: int = Field(ge=0, le=10_000)


def commit_payouts(db: Session) -> None:
    """Commit the claimed payouts now so the provider calls (outbox, after commit) run before the response is
    built; the reply then shows 'released' when the partner answered, or 'releasing' while it retries (audit C2)."""
    db.commit()


def settled(db: Session, out: dict) -> dict:
    """A resolution result re-read after the payouts ran (state/outcome may have moved to closed)."""
    if isinstance(out, dict) and out.get("deal_id"):
        deal = service.get_deal(db, out["deal_id"])
        out = {**out, "state": deal.state, "outcome": deal.outcome}
    return out


@router.post("/disputes/{dispute_id}/mediator")
def mediator(dispute_id: str, body: MediatorIn, p: Moderator,
             db: DB) -> dict:
    staffqueue.refuse_party(db, staffqueue.deal_of_dispute(db, dispute_id), p.user_id)
    d = settlement.assign_mediator(db, dispute_id, body.mediator_id, p.user_id)
    staffaudit.record(db, p, "escrow.assign_mediator", [body.mediator_id], ("escrow_dispute", dispute_id), body.reason)
    return {"dispute_id": d.id, "mediator_id": d.mediator_id}


@router.post("/disputes/{dispute_id}/apply-split")
def apply_split(dispute_id: str, body: ResolutionIn, p: Moderator,
                db: DB) -> dict:
    """Staff apply the money split decided through the governance ladder (mediation/arbitration outcome)."""
    staffqueue.refuse_party(db, staffqueue.deal_of_dispute(db, dispute_id), p.user_id)
    split = {"buyer_bps": body.buyer_bps, "seller_bps": body.seller_bps}
    if db.get(EscrowDispute, dispute_id) is not None:  # kept by escrow itself: same rules as /resolve, decided once
        done = settlement.resolve_local(db, dispute_id, p.user_id, True, body.buyer_bps, body.seller_bps)
    else:
        done = settlement.apply_resolution(db, dispute_id, split, actor=p.user_id)
    out = staffaudit.audited(db, p, "escrow.apply_split", done, ("escrow_dispute", dispute_id), body.reason)
    commit_payouts(db)
    return settled(db, out)


class FundingReviewIn(BaseModel):
    accept: bool
    note: str = Field(default="", max_length=500)


@router.post("/deals/{deal_id}/funding-review")
def funding_review(deal_id: str, body: FundingReviewIn, p: Moderator, db: DB) -> dict:
    """Staff decide a funding the partner reported with a different amount/currency/account (held, not funded)."""
    staffqueue.refuse_party(db, service.get_deal(db, deal_id), p.user_id)
    out = staffaudit.audited(db, p, "escrow.funding_review",
                             webhooks.review_funding(db, deal_id, p.user_id, body.accept, body.note),
                             ("escrow_deal", deal_id), body.note)
    commit_payouts(db)
    return out


class RefundDecisionIn(BaseModel):
    action: Literal["again", "by_hand"]
    note: str = Field(min_length=5, max_length=500)


@router.post("/staff/refunds/{refund_id}")
def staff_refund(refund_id: str, body: RefundDecisionIn, p: Admin, db: DB) -> dict:
    """Admins: a buyer's payment that could not be sent back: send it again, or record that it was returned by hand."""
    staffqueue.refuse_party(db, returns.deal_of(db, refund_id), p.user_id)
    out = staffaudit.audited(db, p, f"escrow.refund_{body.action}",
                             returns.decide(db, refund_id, p.user_id, body.action == "again", body.note),
                             ("escrow_refund", refund_id), body.note)
    commit_payouts(db)
    return out


@router.get("/staff/queue")
def staff_queue(p: Moderator, db: DB) -> dict:
    """Staff: held fundings, open disputes, stopped payouts and refunds (ids, states and amounts; no member text)."""
    return staffaudit.audited(db, p, "escrow.queue_view", staffqueue.queue(db, p.user_id), ("escrow_queue", None))


@router.get("/staff/disputes/{dispute_id}")
def staff_dispute(dispute_id: str, p: Moderator, db: DB) -> dict:
    """Staff: one dispute with the statement its opener wrote for whoever decides it. Logged each time."""
    return staffaudit.audited(db, p, "escrow.dispute_view", staffqueue.dispute_detail(db, dispute_id, p.user_id),
                              ("escrow_dispute", dispute_id))


class FeeIn(BaseModel):
    status: Literal["invoiced", "paid", "waived", "settled"]
    invoice_ref: str = Field(default="", max_length=64)
    note: str = Field(default="", max_length=500)


@router.get("/staff/fees")
def staff_fees(p: Admin, db: DB, status: Annotated[str | None, Query(max_length=16)] = None) -> dict:
    """Admins: Agora's fees on card deals: totals per currency and state, and the lines (oldest first)."""
    return staffaudit.audited(db, p, "escrow.fees_view", fees.staff_list(db, status), ("escrow_fees", None))


@router.post("/staff/fees/{fee_id}")
def staff_fee(fee_id: str, body: FeeIn, p: Admin, db: DB) -> dict:
    """Admins: record what happened to one fee outside Agora: invoiced (with the invoice number), paid, waived."""
    return staffaudit.audited(db, p, "escrow.fee_" + body.status,
                              fees.move(db, fee_id, body.status, p.user_id, body.invoice_ref, body.note),
                              ("escrow_fee", fee_id), body.note)
