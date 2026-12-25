"""Disputes: open, name a mediator, decide, divide the money. Re-exported by settlement.py."""
from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.models import User

from . import money, payout
from .base import _expect, _notify, already_done, get_deal, milestones, record, require_role, role_of
from .finish import SETTLED, _build, _maybe_finish
from .killswitch import require_payments_open
from .models import EscrowDeal, EscrowDispute
from .providers import get_psbt_coordinator

log = logging.getLogger("agora.escrow")


def open_dispute(db: Session, deal_id: str, user_id: str, statement: str) -> dict:
    deal = get_deal(db, deal_id)
    require_role(db, deal, user_id)
    if deal.state == "disputed":
        return {"deal_id": deal.id, "dispute_id": deal.dispute_id, "state": deal.state}
    _expect(deal, "funded", "in_progress")
    parties = [p for p in (deal.buyer_id, deal.seller_id) if p]
    dispute_id, via = None, "local"
    arb = (deal.meta or {}).get("arbiter") or {}
    if arb.get("status") == "accepted":  # the named arbiter decides; governance ladder is the fallback only
        local = EscrowDispute(deal_id=deal.id, opened_by=user_id, statement=statement[:5000],
                              mediator_id=arb["user_id"])
        db.add(local)
        db.flush()
        deal.dispute_id = local.id
        record(db, deal, user_id, "disputed", "disputed", dispute_id=local.id, via="arbiter")
        for p in [*parties, arb["user_id"]]:
            _notify(db, p, "escrow_disputed", "An escrow deal is in dispute", deal)
        return {"deal_id": deal.id, "dispute_id": local.id, "via": "arbiter", "state": deal.state}
    try:
        from .settlement import _governance

        governance = _governance()
        try:
            res = governance.open_dispute(db, user_id, "escrow_deal", deal.id, parties, statement[:5000], money=True)
        except TypeError:  # older signature without the money flag
            res = governance.open_dispute(db, user_id, "escrow_deal", deal.id, parties, statement[:5000])
        dispute_id, via = (res or {}).get("id") or (res or {}).get("dispute_id"), "governance"
    except ImportError:
        pass
    except Exception:
        log.exception("governance.open_dispute failed; using local dispute record")
    if not dispute_id:
        local = EscrowDispute(deal_id=deal.id, opened_by=user_id, statement=statement[:5000])
        db.add(local)
        db.flush()
        dispute_id, via = local.id, "local"
    deal.dispute_id = dispute_id
    record(db, deal, user_id, "disputed", "disputed", dispute_id=dispute_id, via=via)
    for p in parties:
        _notify(db, p, "escrow_disputed", "An escrow deal is in dispute", deal)
    return {"deal_id": deal.id, "dispute_id": dispute_id, "via": via, "state": deal.state}


def assign_mediator(db: Session, dispute_id: str, mediator_id: str, moderator_id: str) -> EscrowDispute:
    d = db.get(EscrowDispute, dispute_id)
    if d is None:
        raise NotFound("dispute not found")
    deal = get_deal(db, d.deal_id)
    if d.status != "open":
        raise Conflict(f"this dispute is already {d.status}")
    if mediator_id in (deal.buyer_id, deal.seller_id) or role_of(db, deal, mediator_id) is not None:
        raise BadRequest("a party cannot mediate its own dispute")
    who = db.get(User, mediator_id)
    if who is None or who.is_agent or who.status != "active" or not who.adult_confirmed:
        raise BadRequest("the mediator must be an active member who is 18 or older")
    if d.mediator_id == mediator_id:
        return d  # already assigned: nothing to record twice
    d.mediator_id = mediator_id
    record(db, deal, moderator_id, "mediator_assigned", None, dispute_id=d.id, mediator_id=mediator_id)
    _notify(db, mediator_id, "escrow_mediator", "You were asked to decide an escrow dispute", deal)
    return d


def resolve_local(db: Session, dispute_id: str, user_id: str, is_moderator: bool, buyer_bps: int,
                  seller_bps: int) -> dict:
    """Mediator/moderator decision on a local dispute. Only an OPEN dispute of a deal still in dispute can be
    resolved, exactly once (conditional update; audit M11)."""
    d = db.get(EscrowDispute, dispute_id)
    if d is None:
        raise NotFound("dispute not found")
    if not (is_moderator or user_id == d.mediator_id):
        raise Forbidden("only the assigned mediator or a moderator can resolve")
    try:
        deal = payout.lock_deal(db, dispute_id=d.id)
    except NotFound as exc:
        raise Conflict("this dispute has no deal in dispute") from exc
    if role_of(db, deal, user_id) is not None:
        raise Forbidden("you are part of this deal; a different staff member must decide it")
    db.refresh(d)
    if d.status != "open":
        raise Conflict(f"this dispute is already {d.status}")
    if deal.state != "disputed":
        raise Conflict(f"deal is {deal.state}; expected disputed")
    split = {"buyer_bps": buyer_bps, "seller_bps": seller_bps}
    res = db.execute(update(EscrowDispute).where(EscrowDispute.id == d.id, EscrowDispute.status == "open")
                     .values(status="resolved", resolution=split).execution_options(synchronize_session=False))
    if res.rowcount != 1:
        raise Conflict("this dispute was resolved by someone else")
    db.refresh(d)
    return apply_resolution(db, d.id, split, actor=user_id)


def parse_resolution(resolution: Any) -> dict[str, int] | None:
    """Accept {"buyer_bps","seller_bps"} as a dict or a JSON string; None when it carries no split."""
    if isinstance(resolution, str):
        try:
            resolution = json.loads(resolution)
        except ValueError:
            return None
    if not isinstance(resolution, dict) or "buyer_bps" not in resolution or "seller_bps" not in resolution:
        return None
    return {"buyer_bps": int(resolution["buyer_bps"]), "seller_bps": int(resolution["seller_bps"])}


def note_unsplit_resolution(db: Session, dispute_id: str, payload: dict[str, Any]) -> None:
    """Governance resolved (or gave up on) a dispute without a money split: a moderator must apply one."""
    deal = db.execute(select(EscrowDeal).where(EscrowDeal.dispute_id == dispute_id)).scalar_one_or_none()
    if deal is None or deal.state != "disputed":
        return
    record(db, deal, None, "resolution_needs_split", None, dispute_id=dispute_id,
           outcome=str(payload.get("outcome", ""))[:64], resolved=bool(payload.get("resolved", False)))


def apply_resolution(db: Session, dispute_id: str, resolution: dict[str, Any], actor: str | None = None) -> dict:
    """Split every unsettled milestone per the resolution, once per dispute (the deal row is locked and the
    `resolution:{dispute_id}` event is unique). Card refunds/transfers run after commit with server-only keys."""
    require_payments_open(db)
    deal = payout.lock_deal(db, dispute_id=dispute_id)
    if deal.state != "disputed" or already_done(db, deal.id, f"resolution:{dispute_id}"):
        return {"deal_id": deal.id, "state": deal.state, "outcome": deal.outcome}
    b, s = int(resolution.get("buyer_bps", 0)), int(resolution.get("seller_bps", 0))
    if b < 0 or s < 0 or b + s != money.BPS:
        raise BadRequest("buyer_bps + seller_bps must equal 10000")
    card = payout.is_card(deal)
    for ms in milestones(db, deal.id):
        if ms.state in SETTLED or (ms.payout or {}).get("outcome", "").startswith("dispute"):
            continue
        if card and ms.state in ("releasing", "payout_failed"):
            continue  # an approved payout is in flight (or awaiting a retry): it completes as a release
        parts = money.split(ms.amount_minor, b, s, deal.fee_bps)
        key = f"resolve:{dispute_id}:{ms.id}"
        if card:
            ops = []
            if parts["buyer_refund"]:
                ops.append(payout.op("refund", key + ":r", parts["buyer_refund"], "refund"))
            if parts["seller_net"] or parts["fee"]:
                ops.append(payout.op("release", key + ":t", parts["seller_net"] + parts["fee"], "transfer",
                                     fee=parts["fee"]))
            final = "refunded" if parts["seller_net"] + parts["fee"] == 0 else "split"
            payout.claim(db, deal, ms, (ms.state,), amounts=parts, outcome="dispute", final_state=final, ops=ops,
                         event="milestone_settled", actor=actor, event_data={"dispute_id": dispute_id})
        else:
            outcome = "dispute_buyer_wins" if b >= s else "dispute_seller_wins"
            coord = get_psbt_coordinator()
            from .service import key_mode

            if key_mode(deal) == "legacy_agora" and getattr(coord, "needs_wallet_signatures", False):
                raise Conflict("LEGACY Agora-key deals cannot use the real coordinator (no KMS signer exists)")
            pid = _build(deal, {"buyer": parts["buyer_refund"], "seller": parts["seller_net"],
                                "agora_fee": parts["fee"]})
            if key_mode(deal) == "legacy_agora":  # LEGACY: Agora's KMS key co-signs (off by default)
                coord.add_signature(pid, "agora")
            # arbiter mode: the arbiter co-signs from their own wallet via /cosign; Agora signs nothing
            ms.payout = {**parts, "psbt_id": pid, "outcome": outcome}
            ms.state = "releasing"
        db.flush()
    record(db, deal, actor, "resolution_applied", None, idem_key=f"resolution:{dispute_id}", dispute_id=dispute_id,
           buyer_bps=b, seller_bps=s)
    deal.outcome = "refunded" if s == 0 else "split"
    _maybe_finish(db, deal, actor)
    return {"deal_id": deal.id, "state": deal.state, "outcome": deal.outcome}
