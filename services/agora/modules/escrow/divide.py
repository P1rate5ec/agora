"""Divide the open money of a deal between both sides, on every rail: used by dispute decisions and by agreements."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import Conflict

from . import money, payout, spends
from .base import milestones
from .chargebacks import require_uncontested
from .finish import SETTLED
from .keys import key_mode
from .models import EscrowDeal, EscrowMilestone
from .providers import get_psbt_coordinator


def valid(split: dict[str, int]) -> bool:
    b, s = split["buyer_bps"], split["seller_bps"]
    return b >= 0 and s >= 0 and b + s == money.BPS


def open_steps(db: Session, deal: EscrowDeal) -> list[EscrowMilestone]:
    """The steps a division covers. Not covered: settled ones, a card payout already on its way (it completes, or
    waits for its retry), and a Bitcoin payment that was already broadcast."""
    skip = (*SETTLED, "releasing", "payout_failed") if payout.is_card(deal) else SETTLED
    return [m for m in milestones(db, deal.id) if m.state not in skip and not (m.payout or {}).get("txid")]


def open_minor(db: Session, deal: EscrowDeal) -> int:
    return sum(m.amount_minor for m in open_steps(db, deal))


def divide(db: Session, deal: EscrowDeal, buyer_bps: int, seller_bps: int, key: str, why: str, actor: str | None,
           data: dict[str, Any]) -> None:
    """`deal` is locked. `why`: "dispute" (the arbiter or staff decided) or "mutual" (both sides agreed)."""
    require_uncontested(deal)
    steps = open_steps(db, deal)
    if payout.is_card(deal):
        for ms in steps:
            _claim(db, deal, ms, money.split(ms.amount_minor, buyer_bps, seller_bps, deal.fee_bps), f"{key}:{ms.id}",
                   why, actor, data)
        db.flush()
        return
    if steps:
        _one_spend(db, deal, steps, buyer_bps, seller_bps, why, actor)


def _claim(db: Session, deal: EscrowDeal, ms: EscrowMilestone, parts: dict[str, int], key: str, why: str,
           actor: str | None, data: dict[str, Any]) -> None:
    ops = []
    if parts["buyer_refund"]:
        ops.append(payout.op("refund", key + ":r", parts["buyer_refund"], "refund"))
    if parts["seller_net"] or parts["fee"]:
        ops.append(payout.op("release", key + ":t", parts["seller_net"] + parts["fee"], "transfer", fee=parts["fee"]))
    final = "refunded" if parts["seller_net"] + parts["fee"] == 0 else "split"
    payout.claim(db, deal, ms, (ms.state,), amounts=parts, outcome=why, final_state=final, ops=ops,
                 event="milestone_settled", actor=actor, event_data=data)


def _one_spend(db: Session, deal: EscrowDeal, steps: list[EscrowMilestone], buyer_bps: int, seller_bps: int, why: str,
               actor: str | None) -> None:
    """All open steps in ONE transaction (one deposit funds them all, so separate ones would fight over its coins),
    replacing whatever was waiting for signatures. The parties and shares are per step, summed without rounding again."""
    mode, coord = key_mode(deal), get_psbt_coordinator()
    if mode == "legacy_agora" and getattr(coord, "needs_wallet_signatures", False):
        raise Conflict("LEGACY Agora-key deals cannot use the real coordinator (no KMS signer exists)")
    if why == "mutual":
        outcome = "mutual_split"
    else:
        outcome = "dispute_buyer_wins" if buyer_bps >= seller_bps else "dispute_seller_wins"
    parts = {m.id: money.split(m.amount_minor, buyer_bps, seller_bps, deal.fee_bps) for m in steps}
    total = {k: sum(p[k] for p in parts.values()) for k in ("buyer_refund", "seller_net", "fee")}
    ids = [m.id for m in steps]
    spends.supersede(db, deal, ids)
    pid = spends.build(db, deal, {"buyer": total["buyer_refund"], "seller": total["seller_net"],
                                  "agora_fee": total["fee"]}, outcome, ids)
    for m in steps:
        m.payout, m.state = {**parts[m.id], "psbt_id": pid, "outcome": outcome}, "releasing"
    db.flush()
    row = spends.get(db, deal, pid)
    if mode == "legacy_agora" and why == "dispute":  # LEGACY: Agora's KMS key co-signs (off by default)
        spends.sign(db, deal, row, "agora", None)
    # arbiter mode: the arbiter co-signs from their own wallet via /cosign; Agora signs nothing
    spends.ask_signers(db, deal, row, but=None)
