"""Card payouts and refunds: claimed once, paid after commit, retried with the same server-only key (audit C2).

1. The caller locks the deal row (`lock_deal`) and claims the milestone with a conditional UPDATE
   (`state -> 'releasing' WHERE state IN from_states`). Only one of two concurrent requests wins the claim.
2. The claim stores the planned provider calls (`payout.ops`, each with a deterministic key such as
   `release:{milestone_id}`; client Idempotency-Keys never reach the provider) and enqueues a side effect.
3. After the claim commits, the side-effect handler calls the provider and records the result in its own
   transaction. A failure after the provider call rolls that back and the retry reuses the same keys, so the
   provider pays at most once. `reconcile` (escrow tick) re-drives milestones stuck in 'releasing'.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.errors import NotFound
from agora.core.ids import utcnow

from .models import EscrowDeal, EscrowMilestone
from .providers import get_card_provider

KIND = "escrow.card_payout"
STUCK_AFTER = timedelta(minutes=10)


class PaymentsPaused(RuntimeError):
    """The "payments" kill switch is on: the outbox retries the payout later."""


def is_card(deal: EscrowDeal) -> bool:
    return deal.rail == "card" or deal.provider == "group_wallet"


def _locking(db: Session, q: Any) -> Any:
    q = q.execution_options(populate_existing=True)
    return q.with_for_update() if db.get_bind().dialect.name == "postgresql" else q


def lock_deal(db: Session, deal_id: str | None = None, dispute_id: str | None = None) -> EscrowDeal:
    """Row-lock the deal (FOR UPDATE on Postgres) and reload it and its milestones from the database."""
    db.flush()
    q = select(EscrowDeal).where(EscrowDeal.id == deal_id if deal_id else EscrowDeal.dispute_id == dispute_id)
    deal = db.execute(_locking(db, q)).scalar_one_or_none()
    if deal is None:
        raise NotFound("deal not found" if deal_id else "no deal for this dispute")
    db.execute(select(EscrowMilestone).where(EscrowMilestone.deal_id == deal.id)
               .execution_options(populate_existing=True)).scalars().all()
    return deal


def op(kind: str, key: str, amount: int, ref_name: str, fee: int = 0) -> dict[str, Any]:
    return {"op": kind, "key": key, "amount": int(amount), "fee": int(fee), "ref_name": ref_name}


def claim(db: Session, deal: EscrowDeal, ms: EscrowMilestone, from_states: tuple[str, ...], *, amounts: dict,
          outcome: str | None, final_state: str, ops: list[dict], event: str, actor: str | None,
          event_data: dict | None = None) -> bool:
    """Move the milestone to 'releasing' iff it is still in `from_states`; enqueue the payout. False: lost the race."""
    payout: dict[str, Any] = {**amounts, "pending": True, "final_state": final_state, "ops": ops,
                              "event": {"action": event, "data": dict(event_data or {})}}
    if outcome:
        payout["outcome"] = outcome
    db.flush()
    res = db.execute(update(EscrowMilestone)
                     .where(EscrowMilestone.id == ms.id, EscrowMilestone.state.in_(from_states))
                     .values(state="releasing", payout=payout, updated_at=utcnow())
                     .execution_options(synchronize_session=False))
    db.refresh(ms)
    if res.rowcount != 1:
        return False
    sideeffects.enqueue(db, KIND, {"milestone_id": ms.id, "actor": actor}, key=f"escrow:payout:{ms.id}")
    return True


def pending(ms: EscrowMilestone) -> bool:
    return ms.state == "releasing" and bool((ms.payout or {}).get("pending"))


@sideeffects.handler(KIND)
def run_payout(db: Session, payload: dict[str, Any]) -> None:
    """Outbox handler (after commit; retried). Idempotent: a recorded payout is never sent again."""
    from .killswitch import payments_paused
    from .service import record
    from .settlement import _maybe_finish

    if payments_paused(db):
        raise PaymentsPaused("payments kill switch is on")
    row = db.get(EscrowMilestone, payload["milestone_id"])
    if row is None:
        return
    deal = lock_deal(db, row.deal_id)
    ms = db.get(EscrowMilestone, row.id)
    if ms is None or not pending(ms):
        return
    plan = dict(ms.payout or {})
    prov, hold = get_card_provider(), deal.hold_ref or f"wallet:{deal.id}"
    refs: dict[str, Any] = {}
    for o in plan.get("ops") or []:
        if o["op"] == "refund":
            res = prov.refund(hold, o["amount"], o["key"], seller_account=deal.seller_account)
        else:
            res = prov.release(hold, deal.seller_account or f"seller:{deal.seller_id}", o["amount"], o["fee"],
                               o["key"], currency=deal.currency)
        refs[o["ref_name"]] = res.get("ref")
    ev, final = plan.get("event") or {}, plan.get("final_state", "released")
    for k in ("pending", "final_state", "ops", "event"):
        plan.pop(k, None)
    ms.payout, ms.state = {**plan, **refs}, final
    actor = payload.get("actor")
    record(db, deal, actor, ev.get("action", "milestone_released"), None, idem_key=f"payout:{ms.id}",
           milestone_id=ms.id, **(ev.get("data") or {}))
    _maybe_finish(db, deal, actor)


def reconcile(db: Session, now: datetime | None = None) -> list[dict[str, Any]]:
    """Re-drive card milestones stuck in 'releasing' (their outbox row died or was lost). Same keys: no double pay."""
    from datetime import UTC

    now = now or utcnow()
    out: list[dict[str, Any]] = []
    rows = db.execute(select(EscrowMilestone, EscrowDeal).join(EscrowDeal, EscrowDeal.id == EscrowMilestone.deal_id)
                      .where(EscrowMilestone.state == "releasing")).all()
    for ms, deal in rows:
        upd = ms.updated_at if ms.updated_at.tzinfo else ms.updated_at.replace(tzinfo=UTC)
        if not is_card(deal) or not pending(ms) or now - upd < STUCK_AFTER:
            continue
        if sideeffects.enqueue(db, KIND, {"milestone_id": ms.id, "actor": None}, key=f"escrow:payout:{ms.id}"):
            out.append({"deal_id": deal.id, "milestone_id": ms.id, "action": "payout_retry"})
    return out
