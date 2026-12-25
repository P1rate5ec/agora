"""Spend approvals: what an agent wants to pay for outside its allowance, waiting for its owner.

They live in the shared approvals queue of the agents module (`agents_approvals`, action "spend"). Approving moves no
money: it lets the agent make this one payment request once, before the approval runs out."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import identity, purposes
from .models import SpendRecord

MAX_WAITING = 20  # per agent: more would only bury the owner
ASK_AGAIN_AFTER = timedelta(hours=24)  # after a "no" to exactly the same payment
KEYS = ("amount_minor", "currency", "purpose", "counterparty_id")


def aware(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=utcnow().tzinfo) if d is not None and d.tzinfo is None else d


def _same(payload: dict[str, Any] | None, want: dict[str, Any]) -> bool:
    return all(((payload or {}).get(k) or "") == (want[k] or "") for k in KEYS)


def _live(status: str, now: datetime) -> list[Any]:
    from agora.modules.agents.models import Approval

    return [Approval.action == "spend", Approval.status == status, Approval.expires_at > now]


def request(db: Session, info: dict[str, Any], want: dict[str, Any], why: str) -> dict[str, Any]:
    """Queue the payment for the owner (an identical one still waiting is reused) and say so to the calling module.
    Call it with the agent's spend lock held, so that two identical requests cannot both be new."""
    from agora.modules.agents.models import Approval

    now, agent_id, owner_id = utcnow(), info["agent_id"], info["owner_id"]
    waiting = db.execute(select(Approval).where(Approval.owner_id == owner_id, Approval.agent_id == agent_id,
                                                *_live("pending", now))).scalars().all()
    for a in waiting:
        if _same(a.payload, want):
            return {"allowed": False, "reason": why, "needs_human": True, "approval_id": a.id}
    recent_no = db.execute(select(Approval.payload).where(
        Approval.owner_id == owner_id, Approval.agent_id == agent_id, Approval.action == "spend",
        Approval.status == "rejected", Approval.decided_at > now - ASK_AGAIN_AFTER)).scalars()
    if any(_same(p, want) for p in recent_no):
        return {"allowed": False, "reason": "the owner said no to this payment", "needs_human": False}
    if len(waiting) >= MAX_WAITING:
        return {"allowed": False, "reason": "too many payments are already waiting for the owner", "needs_human": False}
    appr = Approval(owner_id=owner_id, agent_id=agent_id, action="spend", status="pending",
                    payload={**want, "reason": why, "via": "passport.allowance"})
    db.add(appr)
    db.flush()
    notify(db, owner_id, "agents.approval", "Your AI agent wants to spend money: approval needed", "",
           {"approval_id": appr.id, "link": "/agent-passport?tab=approvals"})
    return {"allowed": False, "reason": why, "needs_human": True, "approval_id": appr.id}


def _is_used(db: Session, approval_id: str) -> bool:
    return db.execute(select(SpendRecord.id).where(SpendRecord.approval_id == approval_id)).first() is not None


def find_approved(db: Session, info: dict[str, Any], want: dict[str, Any]) -> str | None:
    """An unused approval for exactly this payment. Escrow and Second Opinion ask again without naming one."""
    from agora.modules.agents.models import Approval

    rows = db.execute(select(Approval).where(Approval.owner_id == info["owner_id"], Approval.agent_id == info["agent_id"],
                                             *_live("approved", utcnow())).order_by(Approval.created_at)).scalars()
    return next((a.id for a in rows if _same(a.payload, want) and not _is_used(db, a.id)), None)


def check_approved(db: Session, info: dict[str, Any], approval_id: str, want: dict[str, Any]) -> str:
    """"" when the approval covers exactly this payment now, otherwise the reason it does not."""
    from agora.modules.agents.models import Approval

    a = db.get(Approval, approval_id, populate_existing=True)
    if a is None or a.owner_id != info["owner_id"] or a.agent_id != info["agent_id"] or a.action != "spend":
        return "approval not found"
    if a.status != "approved":
        return f"approval is {a.status}"
    if (aware(a.expires_at) or utcnow()) <= utcnow():
        return "approval has expired"
    # An approval from before currencies were recorded names none: then the caller's currency cannot be checked.
    have = a.payload or {}
    if not _same(have if "currency" in have else {**have, "currency": want["currency"]}, want):
        return "approval does not match this spend"
    return "approval already used" if _is_used(db, approval_id) else ""


def _state(a: Any, used: set[str], working: set[str], now: datetime) -> str:
    if a.status == "rejected":
        return "declined"
    if a.id in used:
        return "used"
    if (aware(a.expires_at) or now) <= now:
        return "expired"
    if a.agent_id not in working:
        return "agent_stopped"
    return "waiting" if a.status == "pending" else "approved"


def _out(db: Session, owner_id: str, rows: list[Any]) -> list[dict[str, Any]]:
    now = utcnow()
    agents = {i["agent_id"]: i for i in identity.agents_of(db, owner_id)}
    working = {k for k, i in agents.items() if i["status"] == "active"}
    ids = [a.id for a in rows]
    used = set(db.execute(select(SpendRecord.approval_id).where(SpendRecord.approval_id.in_(ids))).scalars()) if ids else set()
    names = identity.names_for(db, owner_id, {str((a.payload or {}).get("counterparty_id") or "") for a in rows})
    out = []
    for a in rows:
        p = a.payload or {}
        out.append({"id": a.id, "agent_id": a.agent_id, "agent_name": agents[a.agent_id]["name"] if a.agent_id in agents else "An agent",
                    "state": _state(a, used, working, now), "amount_minor": p.get("amount_minor"),
                    "currency": p.get("currency") or purposes.currency_in(str(p.get("purpose") or "")) or "",
                    "purpose": p.get("purpose"), "purpose_label": purposes.label(str(p.get("purpose") or "")),
                    "to_name": names.get(str(p.get("counterparty_id") or "")), "reason": p.get("reason"),
                    "created_at": a.created_at, "decided_at": a.decided_at, "expires_at": a.expires_at})
    return out


def waiting_counts(db: Session, owner_id: str) -> dict[str, int]:
    from agora.modules.agents.models import Approval

    q = select(Approval.agent_id, func.count()).where(Approval.owner_id == owner_id, *_live("pending", utcnow()))
    return {str(aid): n for aid, n in db.execute(q.group_by(Approval.agent_id))}


def list_for_owner(db: Session, owner_id: str, waiting_only: bool, limit: int, offset: int) -> list[dict[str, Any]]:
    from agora.modules.agents.models import Approval

    q = select(Approval).where(Approval.owner_id == owner_id, Approval.action == "spend")
    if waiting_only:
        working = [i["agent_id"] for i in identity.agents_of(db, owner_id) if i["status"] == "active"]
        q = q.where(*_live("pending", utcnow()), Approval.agent_id.in_(working))
    rows = db.execute(q.order_by(Approval.created_at.desc(), Approval.id).limit(limit).offset(offset)).scalars().all()
    return _out(db, owner_id, list(rows))


def _mine(db: Session, owner_id: str, approval_id: str) -> Any:
    from agora.modules.agents.models import Approval

    a = db.get(Approval, approval_id, populate_existing=True)
    if a is None or a.owner_id != owner_id or a.action != "spend":
        raise NotFound("approval not found")
    return a


def decide(db: Session, owner_id: str, approval_id: str, approve: bool) -> dict[str, Any]:
    _mine(db, owner_id, approval_id)
    from agora.modules.agents import personal

    return _out(db, owner_id, [personal.decide(db, owner_id, approval_id, approve)])[0]


def take_back(db: Session, owner_id: str, approval_id: str) -> dict[str, Any]:
    """The owner changed their mind before the agent used the approval."""
    from .allowance import lock_agent

    lock_agent(db, str(_mine(db, owner_id, approval_id).agent_id))  # the agent may be spending on it right now
    a = _mine(db, owner_id, approval_id)
    if a.status != "approved":
        raise Conflict("this approval is not open")
    if _is_used(db, approval_id):
        raise Conflict("the agent has already used this approval")
    a.status, a.decided_at = "rejected", utcnow()
    db.flush()
    return _out(db, owner_id, [a])[0]
