"""Releases, refunds and disputes. Card money moves only at the partner; crypto needs 2 of 3 signatures."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden

from . import compliance, money, payout
from .finish import SETTLED, _build, _maybe_finish
from .killswitch import require_payments_open
from .models import EscrowMilestone
from .providers import can_spend, get_psbt_coordinator, required_cosigners
from .service import (
    _expect,
    already_done,
    get_deal,
    get_milestone,
    record,
    require_role,
)

log = logging.getLogger("agora.escrow")


# --- milestone evidence ----------------------------------------------------------------------------
def condition_met(db: Session, ms: EscrowMilestone) -> tuple[bool, str]:
    ev, params = ms.evidence or {}, ms.condition_params or {}
    if ms.state not in ("delivered", "releasing"):
        return False, "not delivered"
    if ms.condition == "hash_match":
        ok = params.get("sha256", "").lower() in ev.get("sha256", [])
        return ok, "delivered file hash matches" if ok else "no delivered file matches the agreed SHA-256"
    if ms.condition == "seal_unsealed":
        seal_id = params.get("seal_id") or ev.get("seal_id")
        try:
            from agora.modules.seal import api as seal
        except ImportError:
            return False, "sealing service unavailable"
        if seal.get_seal(db, seal_id) is None:
            return False, "seal not found"
        ok = bool(seal.is_released(db, seal_id))
        return ok, "sealed result is unsealed" if ok else "sealed result not yet unsealed"
    if ms.condition in ("referee_check", "score_threshold"):
        from .rules import automatic_check

        return automatic_check(db, ms)
    if ms.condition == "deadline":
        delivered = ev.get("delivered_at")
        return bool(delivered), "delivered before the deadline"
    return bool(ev.get("seller_signoff")), "seller signed off; buyer approval completes it"


def verify_delivery_payload(db: Session, deal_id: str, milestone_id: str, user_id: str, payload: bytes) -> bool:
    """Buyer can check a sealed payload against the referenced seal."""
    deal = get_deal(db, deal_id)
    require_role(db, deal, user_id)
    ms = get_milestone(db, deal, milestone_id)
    seal_id = (ms.condition_params or {}).get("seal_id") or (ms.evidence or {}).get("seal_id")
    if not seal_id:
        raise BadRequest("no seal referenced")
    try:
        from agora.modules.seal import api as seal
    except ImportError as exc:
        raise Conflict("sealing service unavailable") from exc
    return bool(seal.verify_payload(db, seal_id, payload))


# --- release ---------------------------------------------------------------------------------------
def approve_release(db: Session, deal_id: str, milestone_id: str, user_id: str,
                    idem_key: str | None = None) -> EscrowMilestone:
    """Buyer approves a delivered milestone. Card: the milestone is claimed ('releasing') and the partner transfer
    runs after commit with the server key `release:{milestone_id}`. Crypto: PSBT, buyer signs, waits for seller.
    `idem_key` (client Idempotency-Key) only dedupes the request; it never reaches the provider."""
    require_payments_open(db)
    deal = get_deal(db, deal_id)
    require_role(db, deal, user_id, "buyer")
    deal = payout.lock_deal(db, deal.id)  # serialises concurrent approvals of this deal
    ms = get_milestone(db, deal, milestone_id)
    if ms.state in ("released", "releasing") or already_done(db, deal.id, idem_key):
        return ms
    _expect(deal, "in_progress")
    if deal.rail == "card" and compliance.kyc_required(deal) and not deal.kyc_cleared:
        raise Conflict("the payment partner's identity check is still pending")
    ok, why = condition_met(db, ms)
    if not ok:
        raise Conflict(f"acceptance condition not met: {why}")
    ms.evidence = {**(ms.evidence or {}), "buyer_signoff": True}
    br = money.release_breakdown(ms.amount_minor, deal.fee_bps)
    if payout.is_card(deal):
        claimed = payout.claim(db, deal, ms, ("delivered",), amounts=br, outcome="release", final_state="released",
                               ops=[payout.op("release", f"release:{ms.id}", br["gross"], "ref", fee=br["fee"])],
                               event="milestone_released", actor=user_id, event_data=br)
        if claimed:
            record(db, deal, user_id, "release_approved", None, idem_key=idem_key or f"approve:{ms.id}",
                   milestone_id=ms.id)
        return ms
    key = idem_key or f"release:{ms.id}"
    coord = get_psbt_coordinator()
    pid = _build(deal, {"seller": br["seller_net"], "agora_fee": br["fee"]})
    ms.payout, ms.state = {**br, "psbt_id": pid, "outcome": "release"}, "releasing"
    if getattr(coord, "needs_wallet_signatures", False):
        # real PSBTs: the buyer's approval is recorded; the buyer then signs the PSBT in their own wallet (/cosign)
        record(db, deal, user_id, "spend_prepared", None, idem_key=key, milestone_id=ms.id, reason="release")
    else:
        coord.add_signature(pid, "buyer")
        record(db, deal, user_id, "release_signed", None, idem_key=key, milestone_id=ms.id, role="buyer")
    _maybe_finish(db, deal, user_id)
    return ms


def spend_for_signing(db: Session, deal_id: str, milestone_id: str, user_id: str) -> dict:
    """The pending spend of a milestone, as a PSBT for the caller's own wallet to sign (parties and arbiter)."""
    from .dealcard import viewer_role

    deal = get_deal(db, deal_id)
    viewer_role(db, deal, user_id)
    ms = get_milestone(db, deal, milestone_id)
    pid = (ms.payout or {}).get("psbt_id")
    if not pid:
        raise Conflict("nothing to sign")
    coord = get_psbt_coordinator()
    from .service import key_mode

    out = {"psbt_id": pid, "psbt": coord.psbt(pid), "outcome": ms.payout["outcome"],
           "needs": sorted(required_cosigners(ms.payout["outcome"], key_mode(deal))),
           "signed": sorted(coord.signers(pid)), "txid": ms.payout.get("txid")}
    if hasattr(coord, "summary"):
        out["summary"] = coord.summary(pid)
    return out


def cosign(db: Session, deal_id: str, milestone_id: str, user_id: str,
           signed_psbt: str | None = None) -> EscrowMilestone:
    """A party adds its signature (from its own wallet) to a pending crypto spend for this milestone.

    With the real coordinator `signed_psbt` is required and every signature in it is verified."""
    require_payments_open(db)
    from .dealcard import viewer_role
    from .service import key_mode

    deal = get_deal(db, deal_id)
    role = viewer_role(db, deal, user_id)
    deal = payout.lock_deal(db, deal.id)
    mode = key_mode(deal)
    if role == "arbiter" and (mode != "arbiter" or (deal.meta.get("arbiter") or {}).get("status") != "accepted"):
        raise Forbidden("your signature is not part of this spend")
    ms = get_milestone(db, deal, milestone_id)
    if ms.state in SETTLED:
        return ms
    pid = (ms.payout or {}).get("psbt_id")
    if not pid:
        raise Conflict("nothing to sign")
    needed = required_cosigners(ms.payout["outcome"], mode)
    if role not in needed:
        raise Forbidden("your signature is not part of this spend")
    coord = get_psbt_coordinator()
    try:
        coord.add_signature(pid, role, signed_psbt)
    except ValueError as exc:  # psbt.SpendError: wrong transaction, missing or invalid signature
        raise BadRequest(str(exc)) from exc
    sigs = coord.signers(pid)
    if needed <= sigs and can_spend(sigs, mode):
        try:
            txid = coord.finalize(pid)
        except RuntimeError as exc:  # chain.BroadcastRejected / node errors: nothing was spent
            raise Conflict(f"the network refused the transaction: {exc}") from exc
        final = {"release": "released", "dispute_seller_wins": "split", "dispute_buyer_wins": "split",
                 "check_release": "released", "timeout_release": "released", "timeout_refund": "refunded"}
        ms.state = final.get(ms.payout["outcome"], "released")
        if ms.state == "split" and not ms.payout.get("seller_net"):
            ms.state = "refunded"
        ms.payout = {**ms.payout, "txid": txid, "signers": sorted(sigs)}
        record(db, deal, user_id, "milestone_settled", None, milestone_id=ms.id, txid=txid)
        _maybe_finish(db, deal, user_id)
    return ms


# --- disputes --------------------------------------------------------------------------------------
def _governance() -> Any:
    """Lazy import of governance.api; raises ImportError when the module is absent (tests patch this)."""
    from agora.modules.governance import api as governance

    return governance


from .disputes import (  # noqa: F401 - re-exported: the dispute steps live in disputes.py
    apply_resolution,
    assign_mediator,
    note_unsplit_resolution,
    open_dispute,
    parse_resolution,
    resolve_local,
)
