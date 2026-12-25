"""What each person sees of a deposit, and the list of deposits a person has a part in."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from agora.core.errors import NotFound
from agora.core.models import Group, GroupMember, User

from . import people
from .common import aware, vault
from .material import has_copy
from .models import IwvAgent, IwvBeneficiary, IwvDeposit, IwvVersion

PAGE = 30


def iso(dt: datetime | None) -> str | None:
    return aware(dt).isoformat() if dt else None  # type: ignore[union-attr]


def due_at(d: IwvDeposit) -> datetime | None:
    return aware(d.last_heartbeat_at) + timedelta(days=d.heartbeat_days) if d.last_heartbeat_at else None  # type: ignore[operator]


def names_of(db: Session, ids: set[str]) -> dict[str, str]:
    ids = {i for i in ids if i and i != "deleted"}
    return {i: n or "Member" for i, n in db.execute(select(User.id, User.display_name).where(User.id.in_(ids)))} if ids else {}


def _can(d: IwvDeposit, roles: set[str], approved: bool) -> list[str]:
    live = d.state in ("active", "release_pending", "releasable")
    breach = (d.trigger or {}).get("kind") == "breach"
    rules = {
        "check_in": live and bool(roles & {"company", "member"}),
        "manage": d.state == "active" and "company" in roles,
        "answer_breach": breach and d.state in ("release_pending", "releasable") and "company" in roles,
        "report_gone": d.state == "active" and bool(roles & {"agent", "beneficiary"}),
        "report_breach": d.state == "active" and "arbiter" in roles,
        "withdraw_breach": breach and d.state in ("release_pending", "releasable") and "arbiter" in roles,
        "decide": "agent" in roles and (d.state == "releasable" or (d.state == "released" and d.mode == "threshold")),
        "withdraw_approval": "agent" in roles and d.state == "releasable" and approved,
        "receive": d.state == "released" and "beneficiary" in roles,
        "leave": live and bool(roles & {"agent", "arbiter", "beneficiary"}),
    }
    return [name for name, ok in rules.items() if ok]


def to_dict(db: Session, d: IwvDeposit, viewer_id: str | None) -> dict:
    """The deposit as `viewer_id` may see it. None (other modules): facts only, no people beyond ids."""
    roles = people.roles_of(db, d, viewer_id) if viewer_id else []
    agents = people.agents_of(db, d.id)
    mine = next((a for a in agents if a.user_id == viewer_id), None)
    inner = bool({"company", "member", "agent", "arbiter"} & set(roles))
    group = db.get(Group, d.group_id) if d.group_id else None
    trigger = dict(d.trigger or {})
    if not inner:
        trigger = {k: v for k, v in trigger.items() if k in ("kind", "at", "closed_at")}
    out: dict[str, Any] = {
        "id": d.id, "title": d.title, "company_id": d.company_id, "group_id": d.group_id, "state": d.state,
        "mode": d.mode, "version": d.version, "artifact_sha256": d.artifact_sha256,
        "artifact_seal_id": d.artifact_seal_id, "key_seal_id": d.key_seal_id if inner or not viewer_id else None,
        "release_agents": [a.user_id for a in agents], "k": d.k, "arbiter_id": d.arbiter_id,
        "heartbeat_days": d.heartbeat_days, "challenge_days": d.challenge_days,
        "last_heartbeat_at": iso(d.last_heartbeat_at), "next_due_at": iso(due_at(d)) if d.state == "active" else None,
        "last_verified_at": iso(d.last_verified_at), "trigger": trigger, "challenge_until": iso(d.challenge_until),
        "released_at": iso(d.released_at), "cancel_at": iso(d.cancel_at),
        "your_role": roles[0] if roles else None, "your_roles": roles,
        "health": people.health(db, d, agents),
    }
    if not viewer_id:
        return out
    rows = people.beneficiary_rows(db, d.id)
    if inner:
        out["history"] = d.history or []
        out["beneficiaries"] = [_recipient(d, b) for b in rows]
    else:
        out["beneficiaries"] = [_recipient(d, b) for b in rows if b.user_id == viewer_id]
    ids = {d.company_id, d.arbiter_id or "", *(a.user_id for a in agents),
           *(b["user_id"] for b in out["beneficiaries"])}
    ids |= {str(h[k]) for h in out.get("history", []) for k in ("by", "user_id") if h.get(k)}
    if trigger.get("by"):
        ids.add(trigger["by"])
    out["names"] = names_of(db, ids)
    out["depositor_name"] = group.name if group else out["names"].get(d.company_id, "A member who left Agora")
    status = people.statuses(db, [a.user_id for a in agents])
    out["agents"] = []
    for a in agents:
        row: dict[str, Any] = {"user_id": a.user_id, "accepted": a.accepted, "approved": a.approved_at is not None,
                               "ready": people.agent_ready(db, d, a, status.get(a.user_id))}
        if "company" in roles and d.mode == "threshold":
            fp = people.current_fingerprint(db, a.user_id)
            row["fingerprint"] = fp or None
            row["public_key"] = vault().public_key(db, a.user_id) if fp else None
        out["agents"].append(row)
    if mine:
        out["your_agent"] = {"accepted": mine.accepted, "approved": mine.approved_at is not None}
    out["can"] = _can(d, set(roles), bool(mine and mine.approved_at))
    if "company" in roles:
        out["can_resplit"] = (d.owner_envelope or {}).get("by") == viewer_id or d.mode == "server"
        out["ciphertext_location"] = d.ciphertext_location
        out["has_copy"] = has_copy(db, d.id)
    return out


def _recipient(d: IwvDeposit, b: IwvBeneficiary) -> dict:
    return {"user_id": b.user_id, "licence_ref": b.licence_ref, "active_until": iso(b.active_until),
            "active": people.is_entitled(d, b)}


def versions(db: Session, d: IwvDeposit) -> list[dict]:
    rows = db.execute(select(IwvVersion).where(IwvVersion.deposit_id == d.id)
                      .order_by(IwvVersion.version.desc()).limit(50)).scalars()
    return [{"version": v.version, "sha256": v.sha256, "seal_id": v.seal_id, "note": v.note,
             "created_at": iso(v.created_at)} for v in rows]


def list_for(db: Session, user_id: str, offset: int = 0, limit: int = PAGE) -> dict:
    """Every deposit the person has a part in, newest first, a page at a time, in a fixed number of queries."""
    mine = select(GroupMember.group_id).where(GroupMember.user_id == user_id, GroupMember.left_at.is_(None))
    named = select(IwvAgent.deposit_id).where(IwvAgent.user_id == user_id)
    receives = select(IwvBeneficiary.deposit_id).where(IwvBeneficiary.user_id == user_id,
                                                       IwvBeneficiary.active.is_(True))
    rows = list(db.execute(select(IwvDeposit).where(or_(
        and_(IwvDeposit.group_id.is_(None), IwvDeposit.company_id == user_id), IwvDeposit.group_id.in_(mine),
        IwvDeposit.id.in_(named), IwvDeposit.arbiter_id == user_id, IwvDeposit.id.in_(receives)))
        .order_by(IwvDeposit.created_at.desc(), IwvDeposit.id).offset(offset).limit(limit + 1)).scalars())
    page = rows[:limit]
    ids = [d.id for d in page]
    group_ids = {d.group_id for d in page if d.group_id}
    role_in = {m.group_id: m.role for m in db.execute(select(GroupMember).where(
        GroupMember.user_id == user_id, GroupMember.left_at.is_(None), GroupMember.group_id.in_(group_ids))).scalars()}
    group_name = {g.id: g.name for g in db.execute(select(Group).where(Group.id.in_(group_ids))).scalars()}
    agent = {a.deposit_id: a for a in db.execute(select(IwvAgent).where(
        IwvAgent.user_id == user_id, IwvAgent.deposit_id.in_(ids))).scalars()}
    recipient = {b.deposit_id: b for b in db.execute(select(IwvBeneficiary).where(
        IwvBeneficiary.user_id == user_id, IwvBeneficiary.deposit_id.in_(ids))).scalars()}
    names = names_of(db, {d.company_id for d in page if not d.group_id})
    items = []
    for d in page:
        roles = []
        if d.group_id in role_in:
            roles.append("company" if role_in[d.group_id] == "admin" else "member")
        elif not d.group_id and d.company_id == user_id:
            roles.append("company")
        a = agent.get(d.id)
        if a is not None:
            roles.append("agent")
        if d.arbiter_id == user_id:
            roles.append("arbiter")
        b = recipient.get(d.id)
        if b is not None and people.is_entitled(d, b):
            roles.append("beneficiary")
        if not roles:  # a licence that ended: no part in it any more
            continue
        items.append({
            "id": d.id, "title": d.title, "state": d.state, "mode": d.mode, "your_roles": roles,
            "depositor_name": group_name.get(d.group_id or "") or names.get(d.company_id, "A member who left Agora"),
            "next_due_at": iso(due_at(d)) if d.state == "active" else None,
            "challenge_until": iso(d.challenge_until), "cancel_at": iso(d.cancel_at),
            "trigger_kind": (d.trigger or {}).get("kind"), "health": d.health,
            "needs_you": _needs_you(d, roles, a, user_id)})
    return {"items": items, "next_offset": offset + limit if len(rows) > limit else None}


def _needs_you(d: IwvDeposit, roles: list[str], a: IwvAgent | None, user_id: str) -> bool:
    ours = bool({"company", "member"} & set(roles))
    if ours and d.state in ("release_pending", "releasable"):
        return True
    if "company" in roles and d.state == "active" and d.health == "broken":
        return True
    if a is not None and ((d.state == "releasable" and a.approved_at is None) or (d.state == "active" and not a.accepted)):
        return True
    opened = any(h.get("action") == "received" and h.get("by") == user_id for h in d.history or [])
    return "beneficiary" in roles and d.state == "released" and not opened


def require_seen(db: Session, deposit_id: str, user_id: str) -> IwvDeposit:
    d = db.get(IwvDeposit, deposit_id)
    if d is None or not people.roles_of(db, d, user_id):
        raise NotFound("deposit not found")
    return d
