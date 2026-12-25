"""Shared pieces of the deal flow: loading and locking deals, roles, the audit trail, notifications.

Re-exported by service.py (other files and tests keep using `service.record`, `service.role_of`, ...).
"""
from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound

from .models import EscrowDeal, EscrowEvent, EscrowMilestone

log = logging.getLogger("agora.escrow")

PURPOSES = ("analysis", "dataset", "hire", "replication_bounty", "workspace", "other")
CONDITIONS = ("hash_match", "seal_unsealed", "both_sign_off", "deadline", "referee_check", "score_threshold")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


# --- helpers ---------------------------------------------------------------------------------------
def get_deal(db: Session, deal_id: str) -> EscrowDeal:
    deal = db.get(EscrowDeal, deal_id)
    if deal is None:
        raise NotFound("deal not found")
    return deal


def milestones(db: Session, deal_id: str) -> list[EscrowMilestone]:
    return list(db.execute(select(EscrowMilestone).where(EscrowMilestone.deal_id == deal_id)
                           .order_by(EscrowMilestone.position)).scalars())


def get_milestone(db: Session, deal: EscrowDeal, milestone_id: str) -> EscrowMilestone:
    ms = db.get(EscrowMilestone, milestone_id)
    if ms is None or ms.deal_id != deal.id:
        raise NotFound("milestone not found")
    return ms


def _is_group_admin(db: Session, group_id: str | None, user_id: str) -> bool:
    if not group_id:
        return False
    from agora.core.groups import membership

    row = membership(db, group_id, user_id)  # today's membership: a past one stays in the table with `left_at` set
    return row is not None and row.role in ("admin", "owner")


def role_of(db: Session, deal: EscrowDeal, user_id: str) -> str | None:
    """A group-funded deal is bought by the GROUP: whoever is an admin of it today acts as the buyer. The admin who
    created the deal loses that role with their admin seat."""
    if user_id == deal.seller_id:
        return "seller"
    if deal.buyer_group_id:
        return "buyer" if _is_group_admin(db, deal.buyer_group_id, user_id) else None
    return "buyer" if user_id == deal.buyer_id else None


def locked(db: Session, deal_id: str, user_id: str, *roles: str) -> tuple[EscrowDeal, str]:
    """The deal, row-locked and re-read, and the caller's role. Every step that changes a deal goes through here (or
    `payout.lock_deal`): two people acting at the same moment are served one after the other, on fresh state."""
    from .payout import lock_deal

    require_role(db, get_deal(db, deal_id), user_id, *roles)  # outsiders never take the lock
    deal = lock_deal(db, deal_id)
    return deal, require_role(db, deal, user_id, *roles)


def person_ok(db: Session, user_id: str | None) -> bool:
    """An active, adult human member: the only kind of person who can be a party, arbiter or mediator."""
    from agora.core.models import User

    who = db.get(User, user_id) if user_id else None
    return who is not None and not who.is_agent and who.status == "active" and bool(who.adult_confirmed)


def require_people(db: Session, deal: EscrowDeal) -> None:
    """Before signing and before money is committed: both sides can still take part in a paid deal."""
    buyer_ok = _group_has_admin(db, deal.buyer_group_id) if deal.buyer_group_id else person_ok(db, deal.buyer_id)
    if not buyer_ok or not person_ok(db, deal.seller_id):
        raise Conflict("one side of this deal cannot take part in paid deals any more; cancel it")


def _group_admins(db: Session, group_id: str, former: bool = False) -> list[str]:
    """Today's admins. `former`: also those who left (only to name who acted in an old entry of the history)."""
    from agora.core.models import GroupMember

    q = select(GroupMember.user_id).where(GroupMember.group_id == group_id, GroupMember.role.in_(("admin", "owner")))
    return list(db.scalars(q if former else q.where(GroupMember.left_at.is_(None))))


def _group_has_admin(db: Session, group_id: str) -> bool:
    return any(person_ok(db, uid) for uid in _group_admins(db, group_id))


def people_on(db: Session, deal: EscrowDeal, side: str) -> list[str]:
    """Who to tell for a side: "buyer" (every admin of a buying group), "seller" or "arbiter"."""
    if side == "seller":
        return [deal.seller_id]
    if side == "arbiter":
        arb = (deal.meta or {}).get("arbiter") or {}
        return [arb["user_id"]] if arb.get("status") in ("nominated", "accepted") else []
    if deal.buyer_group_id:
        return _group_admins(db, deal.buyer_group_id)
    return [deal.buyer_id] if deal.buyer_id else []


def tell(db: Session, deal: EscrowDeal, sides: tuple[str, ...], kind: str, title: str, but: str | None = None) -> None:
    """Notify the named sides, once per person, never the person who just acted (`but`)."""
    for uid in dict.fromkeys(u for side in sides for u in people_on(db, deal, side)):
        if uid != but:
            _notify(db, uid, kind, title, deal)


OTHER = {"buyer": "seller", "seller": "buyer"}


def require_role(db: Session, deal: EscrowDeal, user_id: str, *roles: str) -> str:
    role = role_of(db, deal, user_id)
    if role is None:
        raise NotFound("deal not found")  # no IDOR: outsiders cannot learn the deal exists
    if roles and role not in roles:
        raise Forbidden(f"only the {' or '.join(roles)} can do this")
    return role


def arbiter_deal_ids(db: Session, user_id: str) -> list[str]:
    """Deals that currently name `user_id` as arbiter (nominated or accepted), newest nomination first.
    Indexed on escrow_deals.arbiter_id; only this user's deals are read (audit M4)."""
    deals = db.execute(select(EscrowDeal).where(EscrowDeal.arbiter_id == user_id)).scalars().all()
    live = {d.id for d in deals if ((d.meta or {}).get("arbiter") or {}).get("user_id") == user_id
            and ((d.meta or {}).get("arbiter") or {}).get("status") in ("nominated", "accepted")}
    if not live:
        return []
    rows = db.execute(select(EscrowEvent.deal_id, EscrowEvent.created_at)
                      .where(EscrowEvent.deal_id.in_(live), EscrowEvent.action == "arbiter_nominated")).all()
    latest: dict[str, Any] = {}
    for deal_id, at in rows:
        latest[deal_id] = max(latest.get(deal_id, at), at)
    return sorted(live, key=lambda i: (latest.get(i) is not None, latest.get(i) or 0), reverse=True)


def already_done(db: Session, deal_id: str, idem_key: str | None) -> bool:
    if not idem_key:
        return False
    return db.execute(select(EscrowEvent.id).where(EscrowEvent.deal_id == deal_id,
                                                   EscrowEvent.idem_key == idem_key)).first() is not None


def record(db: Session, deal: EscrowDeal, actor: str | None, action: str, to_state: str | None = None,
           idem_key: str | None = None, **data: Any) -> None:
    before = deal.state
    if to_state:
        deal.state = to_state
    db.add(EscrowEvent(deal_id=deal.id, actor_id=actor, action=action, from_state=before,
                       to_state=deal.state, idem_key=idem_key, data=data))
    db.flush()
    if to_state:
        from . import agentspend

        agentspend.on_state(db, deal)
    events.publish(db, f"escrow.{action}", {"deal_id": deal.id, "state": deal.state, "actor_id": actor,
                                            "buyer_id": deal.buyer_id, "seller_id": deal.seller_id})


def _expect(deal: EscrowDeal, *states: str) -> None:
    if deal.state not in states:
        raise Conflict(f"deal is {deal.state}; expected {' or '.join(states)}")


def _blocked(db: Session, a: str, b: str) -> bool:
    """Fails closed (audit M13): without the moderation module no deal can be made, rather than ignoring blocks."""
    try:
        from agora.modules.moderation import api as moderation
    except ImportError as exc:
        from fastapi import HTTPException

        log.error("moderation module unavailable: refusing the escrow deal (block check cannot run)")
        raise HTTPException(status_code=503, detail="the safety check is unavailable; try again later") from exc
    return bool(moderation.is_blocked(db, a, b))


def _parse_deadline(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    except ValueError as exc:
        raise BadRequest("a deadline must be a date and time") from exc
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _notify(db: Session, user_id: str | None, kind: str, title: str, deal: EscrowDeal) -> None:
    if not user_id:
        return
    try:
        from agora.core.notify import notify

        # the deal's title is the members' own words: it stays inside the deal, not on a lock screen or in an email
        notify(db, user_id, kind, title, "Open the deal to see what happens next.", {"deal_id": deal.id})
    except Exception:
        log.exception("escrow notify failed")
