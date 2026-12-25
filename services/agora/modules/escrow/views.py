"""What a deal looks like from outside: its state, history, money movements and time limits, for whoever may see it."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import agreement, divide, fees, fundingvote, rules, spends, terms
from .base import _group_admins, get_deal, milestones, role_of
from .chargebacks import contested
from .models import EscrowDeal, EscrowDispute, EscrowEvent, EscrowMilestone, EscrowPayout

STAFF_ACTIONS = ("funding_reviewed", "mediator_assigned", "refund_again", "refund_by_hand")
STAFF_DATA = ("note", "mediator_id")


def iso(dt: datetime | None) -> str | None:
    return None if dt is None else (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat()


def deal_status(db: Session, deal_id: str) -> dict[str, Any]:
    """The deal itself; no permission check (callers must check membership)."""
    deal = get_deal(db, deal_id)
    meta = deal.meta or {}
    arb = meta.get("arbiter") or {}
    return {
        "id": deal.id, "state": deal.state, "outcome": deal.outcome, "title": deal.title,
        "description": deal.description, "purpose": deal.purpose, "rail": deal.rail, "currency": deal.currency,
        "total_minor": deal.total_minor, "fee_bps": deal.fee_bps, "buyer_id": deal.buyer_id,
        "buyer_group_id": deal.buyer_group_id, "seller_id": deal.seller_id, "created_by": deal.created_by,
        "buyer_signed": deal.buyer_signed_at is not None, "seller_signed": deal.seller_signed_at is not None,
        "dispute_id": deal.dispute_id, "network": deal.network, "address": deal.address,
        "descriptor": deal.descriptor, "witness_script": deal.witness_script,
        "pubkeys": {"buyer": deal.buyer_pubkey, "seller": deal.seller_pubkey, "agora": deal.agora_pubkey,
                    "arbiter": arb.get("pubkey")},
        "key_mode": meta.get("key_mode"),
        "arbiter": {k: v for k, v in arb.items() if k in ("user_id", "status")} or None,
        "card": meta.get("card"),
        "milestones": [
            {"id": m.id, "position": m.position, "amount_minor": m.amount_minor, "description": m.description,
             "condition": m.condition, "params": m.condition_params,
             "deadline": iso(m.deadline), "state": m.state, "evidence": m.evidence, "payout": dict(m.payout or {}),
             "auto_release_at": iso(rules.release_at(deal, m)), "auto_refund_at": iso(rules.refund_at(deal, m))}
            for m in milestones(db, deal.id)
        ],
    }


def deal_view(db: Session, deal: EscrowDeal, viewer_id: str, role: str) -> dict[str, Any]:
    """Everything the deal page needs, for one viewer."""
    out = deal_status(db, deal.id)
    meta = deal.meta or {}
    offer = agreement.offer_of(deal)
    for m in out["milestones"]:
        if m["state"] == "delivered":
            m["check"] = _check(db, m["id"])
    out.update(
        your_role=role, terms_digest=terms.digest(db, deal), last_change=terms.last_change(db, deal),
        people=people(db, deal), created_at=iso(deal.created_at), updated_at=iso(deal.updated_at),
        payout_ready=bool(deal.seller_account), kyc_cleared=bool(deal.kyc_cleared), payment_open=bool(deal.hold_ref),
        payout_address_set={r: bool((meta.get("payout_addresses") or {}).get(r)) for r in ("buyer", "seller")},
        your_payout_address=(meta.get("payout_addresses") or {}).get(role), deposit=meta.get("deposit"),
        keys_fixed=bool(meta.get("deposit_address")), open_minor=divide.open_minor(db, deal),
        chargeback=meta.get("chargeback"), contested=contested(deal), dispute=dispute_view(db, deal, viewer_id, role),
        settlement=({k: offer[k] for k in ("id", "by_role", "buyer_bps", "open_minor", "note", "at")}
                    if offer and role in ("buyer", "seller") else None),
        spends=[spends.describe(deal, s) for s in spends.of_deal(db, deal, "pending", "broadcast", "confirmed")],
        fee_mode=fees.mode_of(deal), fees=fees.of_deal(db, deal) if role == "seller" else [],
        arbiter_draw=_draw(deal, role), initiated_by_agent=meta.get("initiated_by_agent"),
        funding_vote=fundingvote.current(db, deal) if deal.buyer_group_id and role == "buyer" else None)
    return out


def _check(db: Session, milestone_id: str) -> dict[str, Any]:
    from .settlement import condition_met

    ms = db.get(EscrowMilestone, milestone_id)
    if ms is None:
        return {"automatic": False, "passed": False, "why": ""}
    ok, why = condition_met(db, ms)
    return {"automatic": ms.condition in rules.AUTOMATIC, "passed": ok, "why": why}


def _draw(deal: EscrowDeal, role: str) -> dict[str, Any] | None:
    d = (deal.meta or {}).get("arbiter_draw")
    if not d or role not in ("buyer", "seller"):
        return None
    struck = d.get("struck") or {}
    return {"candidates": d["candidates"], "you_struck": struck.get(role), "done": len(struck) == 2,
            "available": [c for c in d["candidates"] if c not in struck.values()]}


def _last(db: Session, deal: EscrowDeal, action: str) -> EscrowEvent | None:
    return db.scalars(select(EscrowEvent).where(EscrowEvent.deal_id == deal.id, EscrowEvent.action == action)
                      .order_by(EscrowEvent.created_at.desc()).limit(1)).first()


def dispute_view(db: Session, deal: EscrowDeal, viewer_id: str, role: str) -> dict[str, Any] | None:
    """The case for the people in it: who decides, by when, and what both sides wrote."""
    from . import disputes

    ev = disputes.opened_event(db, deal) if deal.dispute_id else None
    if ev is None:
        return None
    d = db.get(EscrowDispute, deal.dispute_id)
    is_open = deal.state == "disputed" and (d is None or d.status == "open")
    via = (ev.data or {}).get("via") or "local"
    mine = disputes.arbiter_decides(db, deal) if via == "arbiter" and is_open else False
    opener = disputes._side_of(db, deal, d) if d is not None else role_of(db, deal, ev.actor_id or "")
    return {"id": deal.dispute_id, "via": via, "open": is_open, "opened_by_role": opener, "opened_at": iso(ev.created_at),
            "decide_by": iso(disputes.decide_by(db, deal)) if via == "arbiter" else None,
            "decider": "arbiter" if mine else ("governance" if via == "governance" else "staff") if is_open else None,
            "mediator_named": bool(d is not None and d.mediator_id and via != "arbiter"),
            "can_withdraw": is_open and d is not None and opener == role and d.opened_by != "system",
            "resolution": (d.resolution or None) if d is not None else None,
            "notes": disputes.notes(db, deal, viewer_id)}


def people(db: Session, deal: EscrowDeal) -> dict[str, dict[str, Any]]:
    """Display names of everyone named on the deal, so no screen has to show an id."""
    from agora.core.models import Group, User

    arb = (deal.meta or {}).get("arbiter") or {}
    draw = (deal.meta or {}).get("arbiter_draw") or {}
    ids = {deal.buyer_id, deal.seller_id, arb.get("user_id"), (deal.meta or {}).get("initiated_by_agent"),
           *(draw.get("candidates") or [])} - {None}
    out = {u.id: {"name": u.display_name if u.status != "deleted" else "Former member", "is_agent": bool(u.is_agent),
                  "active": u.status == "active"}
           for u in db.scalars(select(User).where(User.id.in_(ids)))}
    if deal.buyer_group_id:
        g = db.get(Group, deal.buyer_group_id)
        out[deal.buyer_group_id] = {"name": g.name if g else "A group", "is_agent": False, "active": g is not None,
                                    "is_group": True}
    return out


def audit(db: Session, deal: EscrowDeal, viewer_id: str) -> list[dict[str, Any]]:
    """The history as the people of the deal may see it: who acted by role, staff without name or internal note."""
    arb = (deal.meta or {}).get("arbiter") or {}
    known = {deal.seller_id: "seller", arb.get("user_id"): "arbiter", (deal.meta or {}).get("initiated_by_agent"): "agent"}
    buyers = set(_group_admins(db, deal.buyer_group_id, former=True)) if deal.buyer_group_id else set()
    out = []
    for e in db.scalars(select(EscrowEvent).where(EscrowEvent.deal_id == deal.id)
                        .order_by(EscrowEvent.created_at, EscrowEvent.id)):
        staff = e.action in STAFF_ACTIONS
        if staff or not e.actor_id:
            who = "staff" if staff else "system"
        else:
            data_role = (e.data or {}).get("role")
            who = known.get(e.actor_id) or ("buyer" if e.actor_id in {deal.buyer_id, *buyers} else None) or \
                (data_role if data_role in ("buyer", "seller", "arbiter") else None) or \
                ("arbiter" if e.action.startswith("arbiter_") else "staff")
        out.append({"action": e.action, "from": e.from_state, "to": e.to_state, "by": who,
                    "actor_id": None if who in ("staff", "system") else e.actor_id, "yours": e.actor_id == viewer_id,
                    "data": {k: v for k, v in (e.data or {}).items() if not (staff and k in STAFF_DATA)},
                    "at": iso(e.created_at)})
    return out


def receipts(db: Session, deal: EscrowDeal) -> list[dict[str, Any]]:
    """Every movement of the deal's money, in order: what was paid in, paid out, sent back, and what failed."""
    out: list[dict[str, Any]] = []
    funded = _last(db, deal, "funded")
    if funded is not None:
        out.append({"kind": "funding", "amount_minor": deal.total_minor, "fee_minor": 0, "currency": deal.currency,
                    "status": "paid", "milestone_id": None, "ref": deal.hold_ref if deal.rail == "card" else deal.address,
                    "at": iso(funded.created_at)})
    for p in db.scalars(select(EscrowPayout).where(EscrowPayout.deal_id == deal.id)
                        .order_by(EscrowPayout.created_at, EscrowPayout.id)):
        if p.op == "fee_refund":
            continue  # between Agora and the seller's account; the buyer's refund is its own line
        separate = p.rail == "card" and p.op == "release" and fees.mode_of(deal) == fees.INVOICE
        split = p.rail == "card" and p.op == "release" and not separate  # already the net amount
        out.append({"kind": p.op, "amount_minor": p.amount_minor - (0 if separate or split else p.fee_minor),
                    "fee_minor": p.fee_minor, "fee_invoiced": separate, "currency": p.currency, "status": p.status,
                    "milestone_id": p.milestone_id, "ref": p.provider_ref, "at": iso(p.updated_at)})
    for s in spends.of_deal(db, deal, "pending", "broadcast", "confirmed"):
        for who, amount in ((s.data or {}).get("outputs") or {}).items():
            if who != "agora_fee":
                out.append({"kind": "release" if who == "seller" else "refund", "amount_minor": int(amount), "fee_minor": 0,
                            "currency": "BTC", "status": s.status, "milestone_id": (s.milestone_ids or [None])[0],
                            "ref": s.txid, "network_fee_minor": (s.data or {}).get("miner_fee") or 0, "at": iso(s.updated_at)})
    return out


def deals_of(db: Session, user_id: str, limit: int = 200, offset: int = 0) -> list[dict[str, Any]]:
    """The caller's deals, newest activity first: buyer (also as admin of a buying group), seller, named arbiter.
    A draft someone wrote by hand is not listed for
    the other side until it is proposed; a draft made by a feature both used is."""
    from agora.core.models import GroupMember

    from .base import arbiter_deal_ids

    groups = select(GroupMember.group_id).where(GroupMember.user_id == user_id, GroupMember.left_at.is_(None),
                                                GroupMember.role.in_(("admin", "owner")))
    arb = arbiter_deal_ids(db, user_id)
    rows = db.scalars(select(EscrowDeal).where(
        or_(EscrowDeal.seller_id == user_id, EscrowDeal.buyer_id == user_id, EscrowDeal.id.in_(arb),
            EscrowDeal.buyer_group_id.in_(groups)),
    ).order_by(EscrowDeal.updated_at.desc(), EscrowDeal.id)).all()
    out = []
    for d in rows:
        role = role_of(db, d, user_id) or ("arbiter" if d.id in arb else None)
        if role is None:
            continue
        hidden = d.state == "draft" and (d.meta or {}).get("own_draft") and d.created_by != user_id
        if hidden and role != "arbiter" and not (d.buyer_group_id and role == "buyer"):
            continue
        other = d.seller_id if role == "buyer" else d.buyer_id
        out.append({"id": d.id, "title": d.title, "state": d.state, "total_minor": d.total_minor, "currency": d.currency,
                    "rail": d.rail, "buyer_id": d.buyer_id, "seller_id": d.seller_id, "your_role": role,
                    "buyer_group_id": d.buyer_group_id, "outcome": d.outcome, "updated_at": iso(d.updated_at),
                    "with_id": other, "your_turn": your_turn(db, d, role)})
    out = out[offset:offset + limit]
    names = _names(db, {str(o["with_id"]) for o in out})
    return [{**o, "with_name": names.get(str(o.pop("with_id")), "")} for o in out]


def _names(db: Session, ids: set[str]) -> dict[str, str]:
    from agora.core.models import User

    return {u.id: u.display_name if u.status != "deleted" else "Former member"
            for u in db.scalars(select(User).where(User.id.in_(ids)))}


def your_turn(db: Session, deal: EscrowDeal, role: str) -> bool:
    """Does the deal wait for this person right now?"""
    arb = (deal.meta or {}).get("arbiter") or {}
    if role == "arbiter":
        if deal.rail == "crypto" and any(spends.awaits(s, role) for s in spends.of_deal(db, deal, "pending")):
            return True
        return arb.get("status") == "nominated" and deal.state in terms.PRE_FUNDING or deal.state == "disputed" \
            and arb.get("status") == "accepted" and not deal.outcome
    if deal.state == "draft":
        return True
    if deal.state == "proposed":
        return getattr(deal, f"{role}_signed_at") is None
    if deal.state == "accepted":
        return role == "buyer" and arb.get("status") in (None, "accepted")
    offer = agreement.offer_of(deal)
    if offer and offer["by_role"] != role and deal.state in agreement.STATES:
        return True
    if deal.rail == "crypto" and any(spends.awaits(s, role) for s in spends.of_deal(db, deal, "pending")):
        return True
    states = {m.state for m in milestones(db, deal.id)} if deal.state in ("funded", "in_progress") else set()
    if "payout_failed" in states:
        return True
    return ("pending" in states) if role == "seller" else ("delivered" in states)
