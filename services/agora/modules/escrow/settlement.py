"""Releases, refunds and disputes. Card money moves only at the partner; crypto needs 2 of 3 signatures."""
from __future__ import annotations

import hashlib
import logging
from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden
from agora.core.release_gate import FeatureUnavailable

from . import money, payout, spends
from .finish import SETTLED, _maybe_finish
from .killswitch import require_payments_open
from .models import EscrowDeal, EscrowMilestone, EscrowSpend
from .providers import get_psbt_coordinator
from .service import (
    _expect,
    already_done,
    get_deal,
    get_milestone,
    key_mode,
    locked,
    milestones,
    record,
    require_role,
    tell,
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

            if seal.get_seal(db, seal_id) is None:
                return False, "seal not found"
            ok = bool(seal.is_released(db, seal_id))
        except (ImportError, FeatureUnavailable):
            return False, "sealing service unavailable"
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

        return bool(seal.verify_payload(db, seal_id, payload))
    except (ImportError, FeatureUnavailable) as exc:
        raise Conflict("sealing service unavailable") from exc


# --- release ---------------------------------------------------------------------------------------
def approve_release(db: Session, deal_id: str, milestone_id: str, user_id: str,
                    idem_key: str | None = None) -> EscrowMilestone:
    """Buyer approves a delivered milestone. Card: the milestone is claimed ('releasing') and the partner transfer
    runs after commit with the server key `release:{milestone_id}`. Crypto: PSBT, buyer signs, waits for seller.
    `idem_key` (client Idempotency-Key) only dedupes the request; it never reaches the provider."""
    require_payments_open(db)
    deal, _role = locked(db, deal_id, user_id, "buyer")  # serialises concurrent approvals of this deal
    ms = get_milestone(db, deal, milestone_id)
    # the caller's key is hashed with the step it is for: it can neither approve another step nor collide with the
    # server's own keys in the audit trail (which would block a later payout)
    key = f"client:{hashlib.sha256(f'{ms.id}:{idem_key}'.encode()).hexdigest()[:40]}" if idem_key else None
    if ms.state in ("released", "releasing") or already_done(db, deal.id, key):
        return ms
    _expect(deal, "in_progress")
    require_payable(db, deal)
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
            record(db, deal, user_id, "release_approved", None, idem_key=key or f"approve:{ms.id}",
                   milestone_id=ms.id)
            tell(db, deal, ("seller",), "escrow_approved", "Your delivery was accepted", but=user_id)
        return ms
    coord = get_psbt_coordinator()
    pid = spends.build(db, deal, {"seller": br["seller_net"], "agora_fee": br["fee"]}, "release", [ms.id])
    ms.payout, ms.state = {**br, "psbt_id": pid, "outcome": "release"}, "releasing"
    row = spends.get(db, deal, pid)
    if getattr(coord, "needs_wallet_signatures", False):
        # real PSBTs: the buyer's approval is recorded; the buyer then signs the PSBT in their own wallet (/cosign)
        record(db, deal, user_id, "spend_prepared", None, idem_key=key or f"release:{ms.id}", milestone_id=ms.id,
               reason="release")
    else:
        spends.sign(db, deal, row, "buyer", None)
        record(db, deal, user_id, "release_signed", None, idem_key=key or f"release:{ms.id}", milestone_id=ms.id,
               role="buyer")
    spends.ask_signers(db, deal, row, but=user_id)
    _maybe_finish(db, deal, user_id)
    return ms


def require_payable(db: Session, deal: EscrowDeal) -> None:
    """Before money goes to the seller: their identity check is done and the buyer's bank is not contesting the payment."""
    from .chargebacks import require_uncontested
    from .funding import kyc_ok

    require_uncontested(deal)
    if deal.rail == "card" and not kyc_ok(db, deal):
        raise Conflict("the payment partner's identity check is still pending")


def spend_for_signing(db: Session, deal_id: str, milestone_id: str, user_id: str) -> dict:
    """The pending spend of a milestone, as a PSBT for the caller's own wallet to sign (parties and arbiter)."""
    from .dealcard import viewer_role

    viewer_role(db, get_deal(db, deal_id), user_id)
    deal = payout.lock_deal(db, deal_id)
    viewer_role(db, deal, user_id)
    ms = get_milestone(db, deal, milestone_id)
    if not (ms.payout or {}).get("psbt_id"):
        raise Conflict("nothing to sign")
    return spends.describe(deal, spends.ensure(db, deal, ms), with_psbt=True)


def _signing_role(db: Session, deal: EscrowDeal, user_id: str) -> str:
    from .dealcard import viewer_role

    role = viewer_role(db, deal, user_id)
    arb = (deal.meta or {}).get("arbiter") or {}
    if role == "agent" or (role == "arbiter" and (key_mode(deal) != "arbiter" or arb.get("status") != "accepted")):
        raise Forbidden("your signature is not part of this spend")
    return role


def cosign(db: Session, deal_id: str, milestone_id: str, user_id: str,
           signed_psbt: str | None = None) -> EscrowMilestone:
    """A party adds its signature (from its own wallet) to a pending crypto spend for this milestone.

    With the real coordinator `signed_psbt` is required and every signature in it is verified."""
    require_payments_open(db)
    _signing_role(db, get_deal(db, deal_id), user_id)
    deal = payout.lock_deal(db, deal_id)
    ms = get_milestone(db, deal, milestone_id)
    if ms.state in SETTLED:
        return ms
    if not (ms.payout or {}).get("psbt_id"):
        raise Conflict("nothing to sign")
    sign_spend(db, deal, spends.ensure(db, deal, ms), user_id, signed_psbt)
    return ms


def sign_spend(db: Session, deal: EscrowDeal, row: EscrowSpend, user_id: str, signed_psbt: str | None) -> None:
    """One signature on a (locked) deal's spend; when it is broadcast, every step it pays for is settled."""
    role = _signing_role(db, deal, user_id)
    if not spends.sign(db, deal, row, role, signed_psbt):
        record(db, deal, user_id, "spend_signed", None, spend_id=row.id, role=role)
        return
    signers = sorted((row.data or {}).get("sigs") or [])
    if not row.milestone_ids:
        record(db, deal, user_id, "leftover_refunded", None, idem_key=f"leftover:{row.id}", txid=row.txid)
        return
    final = {"release": "released", "check_release": "released", "timeout_release": "released",
             "timeout_refund": "refunded"}.get(row.outcome, "split")
    for ms in milestones(db, deal.id):
        if ms.id not in row.milestone_ids or ms.state in SETTLED:
            continue
        ms.state = "refunded" if final == "split" and not (ms.payout or {}).get("seller_net") else final
        ms.payout = {**(ms.payout or {}), "txid": row.txid, "signers": signers}
        record(db, deal, user_id, "milestone_settled", None, milestone_id=ms.id, txid=row.txid)
    _maybe_finish(db, deal, user_id)


# --- disputes --------------------------------------------------------------------------------------
def _governance() -> Any:
    """Lazy import of governance.api; raises ImportError when the module is absent (tests patch this)."""
    from agora.core import release
    from agora.modules.governance import api as governance

    if not release.is_running("governance"):  # switched off: nobody could decide the case there
        raise ImportError("the governance module is off")
    return governance


from .disputes import (  # noqa: F401 - re-exported: the dispute steps live in disputes.py
    apply_resolution,
    assign_mediator,
    note_unsplit_resolution,
    open_dispute,
    parse_resolution,
    resolve_local,
)
