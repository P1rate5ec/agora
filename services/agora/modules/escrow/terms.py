"""The agreed terms of a deal as one value: what both sides sign, what a group votes on, and what changed.

`digest(db, deal)` is a SHA-256 over every term that matters (parties, price, currency, fee, steps, card, arbiter). Each
signature stores the digest it was given on; funding refuses a deal whose terms are not the ones both sides signed.
`revise` changes the terms before funding: both signatures fall away, the exact differences go to the audit trail, and
the other side is told. After funding the terms are fixed.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict
from agora.fieldlimits import TEXT

from . import compliance, titlemove
from .base import OTHER, _aware, _expect, locked, milestones, record, tell
from .models import EscrowDeal, EscrowEvent, EscrowMilestone

PRE_FUNDING = ("draft", "proposed", "accepted")
MILESTONE_KEYS = ("amount_minor", "description", "condition", "params", "deadline")


def snapshot(db: Session, deal: EscrowDeal) -> dict[str, Any]:
    arb = (deal.meta or {}).get("arbiter") or {}
    return {
        "title": deal.title, "description": deal.description, "purpose": deal.purpose, "rail": deal.rail,
        "network": deal.network, "buyer_id": None if deal.buyer_group_id else deal.buyer_id,
        "buyer_group_id": deal.buyer_group_id, "seller_id": deal.seller_id, "currency": deal.currency,
        "total_minor": int(deal.total_minor), "fee_bps": int(deal.fee_bps), "card": (deal.meta or {}).get("card") or {},
        "arbiter_id": arb.get("user_id") if arb.get("status") in ("nominated", "accepted") else None,
        "milestones": [{"amount_minor": int(m.amount_minor), "description": m.description, "condition": m.condition,
                        "params": m.condition_params or {},
                        "deadline": _aware(m.deadline).isoformat() if m.deadline else None}
                       for m in milestones(db, deal.id)],
    }


def digest(db: Session, deal: EscrowDeal) -> str:
    text = json.dumps(snapshot(db, deal), sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def note_signature(db: Session, deal: EscrowDeal, role: str, seen: str | None) -> None:
    """Bind a signature to the terms. `seen`: the digest the signer's screen showed (refused when it is outdated)."""
    now = digest(db, deal)
    if seen and seen != now:
        raise Conflict("the terms changed after you opened them; read the new version before you sign")
    deal.meta = {**(deal.meta or {}), "signed_terms": {**((deal.meta or {}).get("signed_terms") or {}), role: now}}


def require_signed(db: Session, deal: EscrowDeal) -> None:
    """Both signatures are on today's terms. Deals signed before digests were kept carry none and pass."""
    signed = (deal.meta or {}).get("signed_terms") or {}
    if signed and any(d != digest(db, deal) for d in signed.values()):
        raise Conflict("the terms are not the ones both sides signed; sign the deal again")


def unsign(deal: EscrowDeal) -> None:
    deal.buyer_signed_at = deal.seller_signed_at = None
    deal.meta = {**(deal.meta or {}), "signed_terms": {}}


def reopen(db: Session, deal: EscrowDeal, actor: str | None, why: str) -> None:
    """The terms are open again: signatures fall away, an accepted deal is only proposed, and a payment page opened for
    the old terms is retired (money that still arrives on it goes straight back to the buyer)."""
    from .holds import retire_hold

    require_not_paying(deal)
    retire_hold(db, deal, actor)
    unsign(deal)
    if deal.state == "accepted":
        record(db, deal, actor, "reopened", "proposed", why=why)


def require_not_paying(deal: EscrowDeal) -> None:
    """Bitcoin only: once the buyer was given the deposit address, coins may already be on their way to it."""
    if deal.rail == "crypto" and (deal.meta or {}).get("deposit_address"):
        raise Conflict("the deposit address was already given to the buyer, so the terms are fixed; cancel the deal "
                       "and make a new one")


def _diff(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for key in ("title", "description", "purpose", "currency", "total_minor"):
        if old[key] != new[key]:
            out.append({"field": key, "before": old[key], "after": new[key]})
    for key in sorted(set(old["card"]) | set(new["card"])):
        a, b = old["card"].get(key), new["card"].get(key)
        if a != b:
            out.append({"field": f"card.{key}", "before": a, "after": b})
    a_ms, b_ms = old["milestones"], new["milestones"]
    for i in range(max(len(a_ms), len(b_ms))):
        a, b = (a_ms[i] if i < len(a_ms) else None), (b_ms[i] if i < len(b_ms) else None)
        if a is None or b is None:
            out.append({"field": f"milestones.{i}", "before": a, "after": b})
            continue
        out.extend({"field": f"milestones.{i}.{k}", "before": a[k], "after": b[k]} for k in MILESTONE_KEYS if a[k] != b[k])
    return out


def revise(db: Session, deal_id: str, user_id: str, changes: dict[str, Any]) -> EscrowDeal:
    """Change title, description, purpose, currency (card), card terms and milestones (all steps, given in full)."""
    from .creation import PURPOSES, add_milestones, clean_milestones
    from .dealcard import normalize_card

    deal, role = locked(db, deal_id, user_id)
    _expect(deal, *PRE_FUNDING)
    require_not_paying(deal)
    before = snapshot(db, deal)
    if changes.get("title") is not None:
        if not str(changes["title"]).strip():
            raise BadRequest("a deal needs a title")
        deal.title = str(changes["title"]).strip()[:200]
    if changes.get("description") is not None:
        deal.description = str(changes["description"])[:TEXT]
    if changes.get("purpose") is not None:
        if changes["purpose"] not in PURPOSES:
            raise BadRequest(f"purpose must be one of {PURPOSES}")
        deal.purpose = changes["purpose"]
    if changes.get("currency") is not None and str(changes["currency"]).upper() != deal.currency:
        cur = str(changes["currency"]).upper()
        if deal.rail == "crypto" or cur == "BTC" or cur not in compliance.get_config().currencies:
            raise BadRequest("unsupported currency for this deal")
        deal.currency = cur
    if changes.get("card") is not None:
        deal.meta = {**(deal.meta or {}), "card": normalize_card({**before["card"], **changes["card"]})}
    if changes.get("milestones") is not None:
        clean = clean_milestones(changes["milestones"])
        db.execute(delete(EscrowMilestone).where(EscrowMilestone.deal_id == deal.id)
                   .execution_options(synchronize_session="fetch"))
        add_milestones(db, deal, clean)
        deal.total_minor = sum(m["amount_minor"] for m in clean)
    titlemove.require_possible(deal)
    compliance.check_limits(db, deal)
    diff = _diff(before, snapshot(db, deal))
    if not diff:
        return deal
    if deal.state != "draft":
        reopen(db, deal, user_id, "terms_changed")
    record(db, deal, user_id, "terms_changed", None, role=role, changes=diff)
    if deal.state != "draft":
        tell(db, deal, (OTHER[role], "arbiter"), "escrow_terms_changed", "The terms of a deal changed", but=user_id)
    return deal


def last_change(db: Session, deal: EscrowDeal) -> dict[str, Any] | None:
    ev = db.scalars(select(EscrowEvent).where(EscrowEvent.deal_id == deal.id, EscrowEvent.action == "terms_changed")
                    .order_by(EscrowEvent.created_at.desc()).limit(1)).first()
    if ev is None:
        return None
    return {"by_role": (ev.data or {}).get("role"), "at": _aware(ev.created_at).isoformat(),
            "changes": (ev.data or {}).get("changes") or []}
