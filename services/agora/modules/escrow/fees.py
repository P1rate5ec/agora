"""Agora's fee on card deals. The percentage is `deal.fee_bps`; this file only says how the fee is collected.

The buyer's card payment lands in the SELLER's own account at the payment partner, so there is nothing at Agora to take
a fee from. Two ways, chosen for a deal when its payment is opened and never changed after that (`meta.fee_mode`):

- `invoice` (default): the seller is paid the full price of a step and owes the fee. Each accepted payout writes one
  `EscrowFee` line (due). Staff bill it and mark it invoiced, paid or waived; the seller sees the same lines.
- `application` (AGORA_ESCROW_CARD_FEE_MODE=application; NOT run against a real partner account): the partner splits the
  payment when the buyer pays (`application_fee_amount`), the seller is paid the price less the fee, and the line is
  written as collected. Money that goes back to the buyer takes its part of the fee with it: an explicit `fee_refund`
  movement of the exact amount, sent before the refund, because the partner's own proportional refund rounds.
  This puts the fee in Agora's account before the work is accepted: a legal decision (COMPLIANCE.md).

One line per step for ever: a payout that fails, returns and is sent again can never bill twice. A step whose payment is
taken back voids its line, or turns it into a credit when the seller already paid it.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from . import compliance, money
from .models import EscrowDeal, EscrowFee, EscrowMilestone, EscrowPayout

INVOICE, APPLICATION = "invoice", "application"
# staff may: due -> invoiced | paid | waived; invoiced -> paid | waived; credit -> settled
MOVES = {"due": ("invoiced", "paid", "waived"), "invoiced": ("paid", "waived"), "credit": ("settled",)}


def is_card(deal: EscrowDeal) -> bool:
    return deal.rail == "card" and not deal.buyer_group_id


def mode_of(deal: EscrowDeal) -> str:
    """How this deal's fee is collected. A deal whose payment was opened before modes existed is invoiced."""
    if not is_card(deal):
        return "taken"  # group wallet and Bitcoin deals: the fee is its own output of the payout
    stored = (deal.meta or {}).get("fee_mode")
    if stored:
        return stored
    return INVOICE if deal.hold_ref or deal.state not in ("draft", "proposed", "accepted") else compliance.card_fee_mode()


def fix_mode(db: Session, deal: EscrowDeal, steps: list[EscrowMilestone]) -> int:
    """Called when a payment page is opened. Returns the fee the partner splits off (0 when it is invoiced)."""
    mode = compliance.card_fee_mode()
    deal.meta = {**(deal.meta or {}), "fee_mode": mode}
    db.flush()
    return sum(step_fee(deal, m) for m in steps) if mode == APPLICATION else 0


def step_fee(deal: EscrowDeal, ms: EscrowMilestone) -> int:
    return money.fee_minor(ms.amount_minor, deal.fee_bps)


def plan(deal: EscrowDeal, ms: EscrowMilestone, ops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The movements of one step, for this deal's way of collecting the fee."""
    if mode_of(deal) != APPLICATION:
        return ops
    kept = sum(o["fee"] for o in ops if o["op"] == "release")
    out = [{**o, "amount": o["amount"] - o["fee"]} if o["op"] == "release" else o for o in ops]
    back = step_fee(deal, ms) - kept
    if back > 0:
        out.insert(0, {"op": "fee_refund", "key": f"fee_return:{ms.id}", "amount": back, "fee": 0, "ref_name": "fee_ref"})
    return [o for o in out if o["amount"] > 0]


# --- the lines ---------------------------------------------------------------------------------------
def _line(db: Session, milestone_id: str) -> EscrowFee | None:
    return db.scalar(select(EscrowFee).where(EscrowFee.milestone_id == milestone_id))


def on_paid(db: Session, deal: EscrowDeal, ms: EscrowMilestone) -> None:
    """Every movement of a step arrived."""
    from .payout import rows_of

    fee = sum(r.fee_minor for r in rows_of(db, ms.id) if r.op == "release" and r.status == "paid")
    if not is_card(deal) or fee <= 0:
        return
    status = "collected" if mode_of(deal) == APPLICATION else "due"
    line = _line(db, ms.id)
    if line is not None:
        if line.status == "void":  # the payout came back and was sent again
            line.status, line.amount_minor = status, fee
        return
    try:
        with db.begin_nested():
            db.add(EscrowFee(deal_id=deal.id, milestone_id=ms.id, seller_id=deal.seller_id, currency=deal.currency,
                             amount_minor=fee, mode=mode_of(deal), status=status))
    except IntegrityError:  # another worker wrote the same line
        return


def on_reversed(db: Session, ms: EscrowMilestone) -> None:
    """The bank returned a payout: nothing is owed until it arrives. A bill already sent or paid stays as it is."""
    line = _line(db, ms.id)
    if line is not None and line.status == "due":
        line.status = "void"


def on_taken_back(db: Session, deal: EscrowDeal, ms: EscrowMilestone, kept: int) -> None:
    """The buyer's bank took this step's money back: no fee, except on what the seller really kept (`kept`)."""
    line = _line(db, ms.id)
    if line is not None and not kept:
        line.status = {"due": "void", "invoiced": "void", "paid": "credit"}.get(line.status, line.status)
    if mode_of(deal) == APPLICATION and step_fee(deal, ms) > kept:
        from . import holds

        holds.enqueue_fee_return(db, deal, str(deal.hold_ref), step_fee(deal, ms) - kept, f"fee_return:{ms.id}")


def backfill(db: Session) -> int:
    """Lines for card payouts that were confirmed before this table existed (or whose line was missed)."""
    from .finish import SETTLED

    rows = db.execute(select(EscrowMilestone, EscrowDeal).join(EscrowDeal, EscrowDeal.id == EscrowMilestone.deal_id)
                      .join(EscrowPayout, EscrowPayout.milestone_id == EscrowMilestone.id)
                      .outerjoin(EscrowFee, EscrowFee.milestone_id == EscrowMilestone.id)
                      .where(EscrowFee.id.is_(None), EscrowMilestone.state.in_(SETTLED), EscrowPayout.rail == "card",
                             EscrowPayout.op == "release", EscrowPayout.status == "paid", EscrowPayout.fee_minor > 0)
                      .limit(500)).all()
    for ms, deal in rows:
        on_paid(db, deal, ms)
    return len(rows)


def view(f: EscrowFee) -> dict[str, Any]:
    from .views import iso

    return {"id": f.id, "deal_id": f.deal_id, "milestone_id": f.milestone_id, "amount_minor": f.amount_minor,
            "currency": f.currency, "status": f.status, "mode": f.mode, "invoice_ref": f.invoice_ref or None,
            "at": iso(f.created_at), "changed_at": iso(f.changed_at)}


def of_deal(db: Session, deal: EscrowDeal) -> list[dict[str, Any]]:
    return [view(f) for f in db.scalars(select(EscrowFee).where(EscrowFee.deal_id == deal.id)
                                        .order_by(EscrowFee.created_at, EscrowFee.id))]


def _totals(db: Session, *where: Any) -> list[dict[str, Any]]:
    rows = db.execute(select(EscrowFee.currency, EscrowFee.status, func.sum(EscrowFee.amount_minor), func.count())
                      .where(*where).group_by(EscrowFee.currency, EscrowFee.status)
                      .order_by(EscrowFee.currency, EscrowFee.status))
    return [{"currency": c, "status": s, "amount_minor": int(a), "count": int(n)} for c, s, a, n in rows]


def mine(db: Session, user_id: str) -> dict[str, Any]:
    """What this member owes, owed or had collected on their own sales, newest first."""
    rows = db.execute(select(EscrowFee, EscrowDeal.title).join(EscrowDeal, EscrowDeal.id == EscrowFee.deal_id)
                      .where(EscrowFee.seller_id == user_id).order_by(EscrowFee.created_at.desc()).limit(200))
    return {"totals": _totals(db, EscrowFee.seller_id == user_id),
            "lines": [{**view(f), "deal_title": title} for f, title in rows]}


def staff_list(db: Session, status: str | None) -> dict[str, Any]:
    from agora.core.models import User

    q = select(EscrowFee, User.display_name, User.status).outerjoin(User, User.id == EscrowFee.seller_id)
    rows = db.execute((q.where(EscrowFee.status == status) if status else q).order_by(EscrowFee.created_at).limit(200))
    return {"totals": _totals(db), "lines": [{**view(f), "seller_id": f.seller_id, "note": f.note or None,
                                              "seller_name": name if state != "deleted" else "Former member"}
                                             for f, name, state in rows]}


def move(db: Session, fee_id: str, to: str, actor: str, invoice_ref: str = "", note: str = "") -> dict[str, Any]:
    """Staff: what happened to a line outside Agora (billed, paid, waived, credit given back)."""
    from .service import get_deal, role_of

    line = db.get(EscrowFee, fee_id, with_for_update=True, populate_existing=True)
    if line is None:
        raise NotFound("fee not found")
    if role_of(db, get_deal(db, line.deal_id), actor) is not None:
        raise Conflict("you are part of this deal; a different staff member must change its fee")
    if to == line.status:
        return view(line)
    if to not in MOVES.get(line.status, ()):
        raise Conflict(f"a fee that is {line.status} cannot become {to}")
    if to == "invoiced" and not invoice_ref.strip():
        raise BadRequest("enter the number of the invoice")
    line.status, line.changed_by, line.changed_at = to, actor, utcnow()
    line.invoice_ref, line.note = (invoice_ref.strip()[:64] or line.invoice_ref), (note.strip()[:500] or line.note)
    db.flush()
    return view(line)
