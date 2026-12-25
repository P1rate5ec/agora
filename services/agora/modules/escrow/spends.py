"""Bitcoin payments out of a deal's address, kept in the database until the network has confirmed them.

The coordinator (providers.py / psbt.py) builds a transaction and checks signatures; this file stores its state after
every step (`escrow_spends`: PSBT, public keys, signatures, never a private key), so a restart or another server
process carries on where the signers left off. One spend can settle several steps of a deal at once: a deal is funded
by one deposit, so a decision about all open steps has to be ONE transaction.

A later decision replaces an unfinished spend (`superseded`). The old PSBT may still exist in someone's wallet; both
transactions use the same coins, so the network accepts only one of them, and nothing is paid twice.
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound

from .base import milestones, record, tell
from .keys import key_mode
from .models import EscrowDeal, EscrowMilestone, EscrowSpend
from .providers import (
    build_spend,
    can_spend,
    get_chain_watcher,
    get_psbt_coordinator,
    may_sign,
    required_cosigners,
)

log = logging.getLogger("agora.escrow")


def awaits(row: EscrowSpend, role: str) -> bool:
    """Is this role's signature still missing on a pending payment?"""
    need = required_cosigners(row.outcome, "arbiter")
    return role in need and role not in ((row.data or {}).get("sigs") or {})


def of_deal(db: Session, deal: EscrowDeal, *status: str) -> list[EscrowSpend]:
    q = select(EscrowSpend).where(EscrowSpend.deal_id == deal.id).order_by(EscrowSpend.created_at)
    return list(db.scalars(q.where(EscrowSpend.status.in_(status)) if status else q))


def build(db: Session, deal: EscrowDeal, outputs: dict[str, int], outcome: str, milestone_ids: list[str]) -> str:
    """Prepare one transaction. Conflict when it cannot be made (no payout address, no confirmed coins, ...)."""
    taken = {(t, int(v)) for s in of_deal(db, deal, "pending") for t, v in (s.data or {}).get("inputs", [])}
    try:
        pid = build_spend(deal, outputs, reserved=taken)
    except ValueError as exc:  # psbt.SpendError
        raise Conflict(f"cannot prepare the crypto spend: {exc}") from exc
    coord = get_psbt_coordinator()
    db.add(EscrowSpend(id=pid, deal_id=deal.id, milestone_ids=list(milestone_ids), outcome=outcome, status="pending",
                       data=coord.export(pid)))
    db.flush()
    coord.forget(pid)
    return pid


def supersede(db: Session, deal: EscrowDeal, milestone_ids: list[str] | None = None) -> None:
    """Drop unfinished spends (all, or those touching these steps) so their coins can be used by the new one."""
    for s in of_deal(db, deal, "pending"):
        if milestone_ids is None or set(s.milestone_ids or []) & set(milestone_ids):
            s.status = "superseded"
    db.flush()


def _load(db: Session, spend_id: str) -> EscrowSpend | None:
    row = db.get(EscrowSpend, spend_id, populate_existing=True)
    if row is not None:
        get_psbt_coordinator().restore(row.id, row.data or {})
    return row


def _save(row: EscrowSpend) -> None:
    coord = get_psbt_coordinator()
    row.data = coord.export(row.id)
    coord.forget(row.id)


def ensure(db: Session, deal: EscrowDeal, ms: EscrowMilestone) -> EscrowSpend:
    """The spend a step waits for. One prepared before spends were stored is prepared again (its signatures are
    gone with the process that held them; the coins are where they were)."""
    pid = (ms.payout or {}).get("psbt_id")
    if not pid:
        raise Conflict("nothing to sign")
    row = _load(db, pid)
    if row is not None:
        return row
    p = ms.payout
    new = build(db, deal, {"buyer": int(p.get("buyer_refund") or 0), "seller": int(p.get("seller_net") or 0),
                           "agora_fee": int(p.get("fee") or 0)}, p["outcome"], [ms.id])
    ms.payout = {**p, "psbt_id": new}
    db.flush()
    row = _load(db, new)
    assert row is not None
    return row


def get(db: Session, deal: EscrowDeal, spend_id: str) -> EscrowSpend:
    row = db.get(EscrowSpend, spend_id)
    if row is None or row.deal_id != deal.id:
        raise NotFound("payment not found")
    _load(db, spend_id)
    return row


def describe(deal: EscrowDeal, row: EscrowSpend, with_psbt: bool = False) -> dict[str, Any]:
    data = row.data or {}
    out: dict[str, Any] = {
        "psbt_id": row.id, "outcome": row.outcome, "status": row.status, "milestone_ids": list(row.milestone_ids or []),
        "needs": sorted(required_cosigners(row.outcome, key_mode(deal))), "signed": sorted(data.get("sigs") or []),
        "any_second_key": row.outcome == "deposit_refund", "txid": row.txid,
        "summary": {"outputs": data.get("outputs") or {}, "miner_fee": data.get("miner_fee") or 0,
                    "dropped_dust": data.get("dropped_dust") or {}}}
    if with_psbt:
        out["psbt"] = get_psbt_coordinator().psbt(row.id)
    return out


def sign(db: Session, deal: EscrowDeal, row: EscrowSpend, role: str, signed_psbt: str | None) -> str | None:
    """Add one key holder's signature; broadcast once the signatures needed are there. Returns the txid then."""
    mode, coord = key_mode(deal), get_psbt_coordinator()
    if row.status == "superseded":
        raise Conflict("a later decision replaced this payment; reload the deal")
    if not may_sign(row.outcome, role, mode):
        raise Forbidden("your signature is not part of this spend")
    if row.txid:
        return row.txid
    try:
        coord.add_signature(row.id, role, signed_psbt)
    except ValueError as exc:  # psbt.SpendError: wrong transaction, missing or invalid signature
        raise BadRequest(str(exc)) from exc
    sigs = coord.signers(row.id)
    if required_cosigners(row.outcome, mode) <= sigs and can_spend(sigs, mode):
        try:
            row.txid = coord.finalize(row.id)
        except RuntimeError as exc:  # chain.BroadcastRejected / node errors: nothing was spent
            raise Conflict(f"the network refused the transaction: {exc}") from exc
        row.status = "broadcast"
    _save(row)
    db.flush()
    return row.txid


def rebuild(db: Session, deal: EscrowDeal, row: EscrowSpend, actor: str) -> EscrowSpend:
    """The same payment prepared afresh (the network refused it, or its fee went stale): everyone signs again."""
    if row.status != "pending":
        raise Conflict("this payment is not waiting for signatures")
    ms = [m for m in milestones(db, deal.id) if m.id in (row.milestone_ids or [])]
    if ms:
        parts = [m.payout or {} for m in ms]
        outputs = {"buyer": sum(int(p.get("buyer_refund") or 0) for p in parts),
                   "seller": sum(int(p.get("seller_net") or 0) for p in parts),
                   "agora_fee": sum(int(p.get("fee") or 0) for p in parts)}
    else:
        outputs = {"buyer": deposited(deal, min_conf())}
    supersede(db, deal, None if not ms else [m.id for m in ms])
    row.status = "superseded"
    db.flush()
    new = build(db, deal, outputs, row.outcome, list(row.milestone_ids or []))
    for m in ms:
        m.payout = {**(m.payout or {}), "psbt_id": new}
    record(db, deal, actor, "spend_rebuilt", None, spend_id=new, replaces=row.id)
    out = db.get(EscrowSpend, new)
    assert out is not None
    ask_signers(db, deal, out, but=actor)
    return out


def ask_signers(db: Session, deal: EscrowDeal, row: EscrowSpend, but: str | None = None) -> None:
    sides = tuple(r for r in sorted(required_cosigners(row.outcome, key_mode(deal))) if r != "agora")
    if row.outcome == "deposit_refund":
        sides = ("buyer", "seller", "arbiter")
    tell(db, deal, sides, "escrow_sign", "A Bitcoin payment waits for your signature", but=but)


def min_conf() -> int:
    return max(1, int(getattr(get_psbt_coordinator(), "min_conf", 1) or 1))


def deposited(deal: EscrowDeal, conf: int) -> int:
    """Satoshis at the deal's address right now, with at least `conf` confirmations (0: seen, not confirmed yet)."""
    return int(get_chain_watcher().funded_amount(deal.address or "", conf)) if deal.address else 0


def recover(db: Session, deal: EscrowDeal, actor: str) -> EscrowSpend:
    """Coins still at the address of a deal that is over (a deposit after the cancellation, too much paid in): prepare
    their return to the buyer. The buyer signs, with the seller or the arbiter as the second key."""
    if deal.rail != "crypto" or not deal.address:
        raise BadRequest("only a Bitcoin deal has a deposit address")
    if deal.state not in ("cancelled", "closed"):
        raise Conflict("the deal is still open; its money moves with the deal")
    waiting = [s for s in of_deal(db, deal, "pending") if not s.milestone_ids]
    if waiting:
        return waiting[0]
    left = deposited(deal, min_conf())
    if left <= 0:
        raise Conflict("no confirmed coins are left at this deal's address")
    pid = build(db, deal, {"buyer": left}, "deposit_refund", [])
    record(db, deal, actor, "leftover_refund_prepared", None, spend_id=pid, amount_minor=left)
    row = db.get(EscrowSpend, pid)
    assert row is not None
    ask_signers(db, deal, row, but=actor)
    return row


def follow_up(db: Session) -> None:
    """Job: a broadcast payment is watched until confirmed, and sent again when the node no longer knows it."""
    coord = get_psbt_coordinator()
    confs = getattr(coord, "confirmations", None)
    if confs is None:
        return
    for row in db.scalars(select(EscrowSpend).where(EscrowSpend.status == "broadcast").limit(200)):
        try:
            coord.restore(row.id, row.data or {})
            try:
                n = confs(row.id)
            except RuntimeError:  # the node forgot it (restarted, or dropped it for a low fee)
                n = -1
                coord.watcher.broadcast(coord.final_transaction(row.id))
            if n >= min_conf():
                row.status = "confirmed"
        except Exception:  # noqa: BLE001 - one payment never stops the others
            log.warning("could not follow up Bitcoin payment %s", row.id)
        finally:
            coord.forget(row.id)
