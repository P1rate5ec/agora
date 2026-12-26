"""Functions other modules may call. Agora never holds or moves funds itself (see README)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import compliance, fees, service, titlemove
from .models import EscrowDeal


def create_deal(db: Session, created_by: str, seller_id: str, title: str, milestones: list[dict],
                buyer_id: str | None = None, buyer_group_id: str | None = None, description: str = "",
                purpose: str = "other", currency: str = "USD", rail: str = "card",
                fee_bps: int | None = None, network: str | None = None, card: dict | None = None,
                arbiter_id: str | None = None, agent_id: str | None = None) -> dict:
    """Create a draft deal. milestones: [{amount_minor, description, condition, params, deadline}].

    card: Deal Card terms {deliverable, check, licence{terms, ipregistry_record_ids}, review_window_hours,
    delivery_deadline, grace_hours, expertise}. arbiter_id: named arbiter (must accept before funding).
    agent_id: pass when an AI agent initiates; requires passport.api.authorize_spend, else Forbidden."""
    deal = service.create_deal(db, created_by, seller_id, title, milestones, buyer_id=buyer_id,
                               buyer_group_id=buyer_group_id, description=description, purpose=purpose,
                               currency=currency, rail=rail, fee_bps=fee_bps, network=network, card=card,
                               arbiter_id=arbiter_id, agent_id=agent_id)
    return deal_status(db, deal.id)


def deal_status(db: Session, deal_id: str) -> dict:
    from . import views

    return views.deal_status(db, deal_id)


def options() -> dict:
    """What a new deal can use on this server (for a create form)."""
    from .creation import CONDITIONS, MAX_MILESTONES, PURPOSES, _node_network

    cfg = compliance.get_config()
    return {"card_currencies": [c for c in cfg.currencies if c != "BTC"], "rails": ["card", "crypto"],
            "bitcoin_network": _node_network() or cfg.default_network, "fee_bps": cfg.fee_bps,
            "max_deal_minor": cfg.max_deal_minor, "identity_check_from_minor": cfg.kyc_threshold_minor,
            "max_milestones": MAX_MILESTONES, "purposes": list(PURPOSES), "conditions": list(CONDITIONS),
            "review_window_hours": cfg.default_review_window_hours, "grace_hours": cfg.default_grace_hours,
            "title_transfer": titlemove.available(), "arbiter_days": cfg.arbiter_days, "max_change_rounds": cfg.max_change_rounds}


def export_user_data(db: Session, user_id: str) -> dict:
    """The member's deals (as buyer, seller, drafter or arbiter) with their history, and what they wrote in disputes."""
    from . import views
    from .models import EscrowDisputeNote

    deals = db.execute(select(EscrowDeal).where(or_(EscrowDeal.buyer_id == user_id, EscrowDeal.seller_id == user_id,
                                                    EscrowDeal.created_by == user_id, EscrowDeal.arbiter_id == user_id))
                       ).scalars().all()
    out = []
    for d in deals:
        status = views.deal_status(db, d.id)
        status["audit"] = [{"action": e["action"], "from": e["from"], "to": e["to"], "actor_is_you": e["yours"],
                            "at": e["at"]} for e in views.audit(db, d, user_id)]
        out.append(status)
    notes = db.scalars(select(EscrowDisputeNote).where(EscrowDisputeNote.author_id == user_id)
                       .order_by(EscrowDisputeNote.created_at))
    return {"escrow_deals": out, "escrow_fees": fees.mine(db, user_id)["lines"],
            "escrow_dispute_notes": [{"deal_id": n.deal_id, "text": n.text, "file_hashes": n.file_hashes or [],
                                      "at": views.iso(n.created_at)} for n in notes]}


# --- wave 2 additions (Deal Card, arbiter, release rules); existing functions above are unchanged -----
def deal_card(db: Session, deal_id: str, viewer_id: str) -> dict:
    """The complete Deal Card as the viewer (buyer, seller or named arbiter) may see it; NotFound otherwise."""
    from . import dealcard

    return dealcard.build_card(db, deal_id, viewer_id)


def nominate_arbiter(db: Session, deal_id: str, user_id: str, arbiter_id: str) -> dict:
    """A party names the arbiter (draft/proposed). Conflict-checked; resets both signatures."""
    from . import dealcard

    dealcard.nominate_arbiter(db, deal_id, user_id, arbiter_id)
    return deal_status(db, deal_id)


def arbiter_respond(db: Session, deal_id: str, arbiter_id: str, accept: bool, pubkey: str | None = None) -> dict:
    from . import dealcard

    dealcard.respond_arbiter(db, deal_id, arbiter_id, accept, pubkey)
    return deal_status(db, deal_id)


def arbiter_conflicts(db: Session, deal_id: str, candidate_id: str) -> list[str]:
    from . import dealcard

    return dealcard.conflicts(db, service.get_deal(db, deal_id), candidate_id)


def arbiter_decide(db: Session, deal_id: str, arbiter_id: str, outcome: str, buyer_bps: int | None = None) -> dict:
    """outcome in {"pay_seller", "refund_buyer", "split"} only."""
    from . import dealcard

    return dealcard.decide(db, deal_id, arbiter_id, outcome, buyer_bps)


def propose(db: Session, deal_id: str, user_id: str) -> dict:
    service.propose(db, deal_id, user_id)
    return deal_status(db, deal_id)


def sign(db: Session, deal_id: str, user_id: str) -> dict:
    """Caller must have checked the user is a human (require_human)."""
    service.sign(db, deal_id, user_id)
    return deal_status(db, deal_id)


def fund(db: Session, deal_id: str, user_id: str, idem_key: str | None = None, client: str | None = None) -> dict:
    """Start paying, or go on: while the payment is open every call returns the same payment page (`checkout_url`)."""
    return service.fund(db, deal_id, user_id, client=client, idem_key=idem_key)


def cancel(db: Session, deal_id: str, user_id: str | None, reason: str = "") -> dict:
    """End a deal nobody paid for yet. Conflict once money is in: then the two sides agree or open a dispute.
    `user_id`: the side that ends it, or None when the calling feature's own flow is over."""
    service.cancel(db, deal_id, user_id, reason)
    return deal_status(db, deal_id)


def cancel_draft(db: Session, deal_id: str, actor_id: str) -> dict:
    """End a deal that is still a draft, for the feature that made it. `actor_id` must be a side of the deal (NotFound
    otherwise); Conflict once it was proposed. Again on a cancelled deal: nothing happens. An AI agent's allowance for the
    draft is given back."""
    service.cancel_draft(db, deal_id, actor_id)
    return deal_status(db, deal_id)


def client_of(header: str | None, user_agent: str | None) -> str | None:
    """The `client` of `fund` from a request's X-Agora-Client and User-Agent headers ("mobile" for the phone app)."""
    return compliance.client_of(header, user_agent)


def card_limits() -> dict:
    """Currencies and the most one card deal can cost, for features that ask for a price before they make the deal."""
    cfg = compliance.get_config()
    return {"currencies": [c for c in cfg.currencies if c != "BTC"], "max_deal_minor": cfg.max_deal_minor}


def mark_funded(db: Session, deal_id: str, source: str = "card") -> dict:
    """For orchestrators/tests: record that the processor confirmed funding (normally the card webhook)."""
    service.mark_funded(db, service.get_deal(db, deal_id), source)
    return deal_status(db, deal_id)


def deliver(db: Session, deal_id: str, milestone_id: str, user_id: str, file_hashes: list[str] | None = None,
            seal_id: str | None = None, note: str = "") -> dict:
    service.deliver(db, deal_id, milestone_id, user_id, file_hashes, seal_id, note)
    return deal_status(db, deal_id)


def approve_release(db: Session, deal_id: str, milestone_id: str, user_id: str) -> dict:
    from . import settlement

    settlement.approve_release(db, deal_id, milestone_id, user_id)
    return deal_status(db, deal_id)


def release_on_check(db: Session, deal_id: str, milestone_id: str, user_id: str | None = None) -> dict:
    """Release a delivered milestone whose automatic check passed (user_id=None: system actor)."""
    from . import rules

    rules.release_on_check(db, deal_id, milestone_id, user_id)
    return deal_status(db, deal_id)


def refund_milestone(db: Session, deal_id: str, milestone_id: str, reason: str = "check_failed") -> dict:
    """System refund of an unreleased milestone (e.g. an orchestrator's failed check). Buyer gets it all back."""
    from . import chargebacks, payout, rules
    from .settlement import SETTLED

    deal = payout.lock_deal(db, service.get_deal(db, deal_id).id)
    ms = service.get_milestone(db, deal, milestone_id)
    if ms.state not in SETTLED and ms.state not in ("releasing", "payout_failed"):
        if deal.state not in ("funded", "in_progress"):
            from agora.core.errors import Conflict

            raise Conflict(f"deal is {deal.state}")
        chargebacks.require_uncontested(deal)
        rules._settle(db, deal, ms, None, "timeout_refund")
        service.record(db, deal, None, "refund_reason", None, milestone_id=ms.id, reason=reason[:64])
    return deal_status(db, deal_id)


def record_score(db: Session, deal_id: str, milestone_id: str, score: float, source: str) -> dict:
    from . import rules

    return rules.record_score(db, deal_id, milestone_id, score, source)


def record_referee_result(db: Session, deal_id: str, milestone_id: str, result: dict) -> dict:
    """Feed a referee.api.run_check(...) result (origin="escrow", origin_ref=milestone_id) to a referee_check milestone."""
    from . import rules

    return rules.record_referee_result(db, deal_id, milestone_id, result)


def tick(db: Session, now=None) -> list[dict]:
    """Apply review-window and delivery-deadline time-outs (idempotent)."""
    from . import rules

    return rules.tick(db, now)


def delete_user_data(db: Session, user_id: str) -> None:
    """user.deleted: deal records are financial records kept for audit; scrub free text the user wrote, and end what
    is not paid for yet (departure.py)."""
    from . import departure

    departure.leave(db, user_id)


def on_switched_on(db: Session, off_since: datetime, now: datetime) -> None:
    """Nobody could deliver, answer or approve while escrow was off: every running time-out moves by that time, so no
    step is paid out or refunded by a silence the switch caused (core/release_resume.py)."""
    from . import rules
    from .models import EscrowDeal, EscrowMilestone

    away = now - off_since
    if away.total_seconds() <= 0:
        return
    q = select(EscrowMilestone).join(EscrowDeal, EscrowDeal.id == EscrowMilestone.deal_id).where(
        EscrowDeal.state.in_(("funded", "in_progress", "disputed")), EscrowMilestone.state.in_(("pending", "delivered")))
    for ms in db.scalars(q):
        ev = dict(ms.evidence or {})
        key = "deadline_extra_seconds" if ms.state == "pending" else "review_extra_seconds"
        ev[key] = int(ev.get(key) or 0) + int(away.total_seconds())
        changes_due = rules._aware(ev.get("changes_due"))
        if changes_due is not None:
            ev["changes_due"] = (changes_due + away).isoformat()
        ms.evidence = ev
    db.flush()
