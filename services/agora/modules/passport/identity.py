"""Look up agents of either kind (built-in `agents_agents` or bring-your-own `byoagent_agents`) without importing their services."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import NotFound
from agora.core.models import User

HIDDEN_OWNER = "An Agora member"
_BIDI = "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"


def _byo(b: Any) -> dict[str, Any]:
    return {"agent_id": b.id, "kind": "byoagent", "user_id": b.user_id, "owner_id": b.owner_id, "name": b.name,
            "status": b.status, "created_at": b.created_at, "revoked_at": b.revoked_at}


def _builtin(a: Any) -> dict[str, Any]:
    return {"agent_id": a.id, "kind": "builtin:" + a.kind, "user_id": a.user_id, "owner_id": a.owner_user_id, "name": a.name,
            "status": "active" if a.enabled else "revoked", "created_at": a.created_at, "revoked_at": None}


def resolve(db: Session, agent_id: str, *, fresh: bool = False) -> dict[str, Any] | None:
    """{agent_id, kind, user_id, owner_id, name, status, created_at, revoked_at, owner_status} or None.

    status: active | paused (the owner's account is not active right now) | revoked. `fresh` re-reads the rows, for a
    decision taken after waiting for a lock."""
    info: dict[str, Any] | None = None
    try:
        from agora.modules.byoagent.models import ByoAgent

        b = db.get(ByoAgent, agent_id, populate_existing=fresh)
        info = _byo(b) if b is not None else None
    except ImportError:
        pass
    if info is None:
        try:
            from agora.modules.agents.models import Agent

            a = db.get(Agent, agent_id, populate_existing=fresh)
            info = _builtin(a) if a is not None else None
        except ImportError:
            pass
    if info is None:
        return None
    owner = db.get(User, info["owner_id"], populate_existing=fresh) if info["owner_id"] else None
    info["owner_status"] = "none" if not info["owner_id"] else owner.status if owner is not None else "deleted"
    if info["status"] == "active" and info["owner_status"] not in ("none", "active"):
        info["status"] = "paused"
    return info


def owned(db: Session, owner_id: str, agent_id: str) -> dict[str, Any]:
    """The agent, for its owner; everyone else gets the same 404 as for an agent that does not exist."""
    info = resolve(db, agent_id)
    if info is None or not owner_id or info["owner_id"] != owner_id:
        raise NotFound("agent not found")
    return info


def agents_of(db: Session, owner_id: str, limit: int = 200) -> list[dict[str, Any]]:
    """The member's own agents of both kinds, working ones first, newest first."""
    out: list[dict[str, Any]] = []
    try:
        from agora.modules.byoagent.models import ByoAgent

        out += [_byo(b) for b in db.execute(select(ByoAgent).where(ByoAgent.owner_id == owner_id)
                                            .order_by(ByoAgent.created_at.desc()).limit(limit)).scalars()]
    except ImportError:
        pass
    try:
        from agora.modules.agents.models import Agent

        out += [_builtin(a) for a in db.execute(select(Agent).where(Agent.owner_user_id == owner_id)
                                                .order_by(Agent.created_at.desc()).limit(limit)).scalars()]
    except ImportError:
        pass
    return sorted(out, key=lambda i: i["status"] != "active")[:limit]


def agent_id_for_user(db: Session, user_id: str) -> str | None:
    """The agent id (either kind) whose own User row is `user_id`, or None. None too when the id is ambiguous:
    a caller that cannot tell which agent is acting must not get anybody's allowance."""
    found: list[str] = []
    try:
        from agora.modules.byoagent.models import ByoAgent

        found += list(db.execute(select(ByoAgent.id).where(ByoAgent.user_id == user_id)).scalars())
    except ImportError:
        pass
    try:
        from agora.modules.agents.models import Agent

        found += list(db.execute(select(Agent.id).where(Agent.user_id == user_id)).scalars())
    except ImportError:
        pass
    return found[0] if len(found) == 1 else None


def is_blocked(db: Session, a: str, b: str) -> bool:
    from agora.modules.moderation import api as mod

    return mod.is_blocked(db, a, b)


def clean_name(value: object, limit: int = 100) -> str:
    """One printable line without control or direction-override characters, which could disguise a name."""
    text = "".join(ch for ch in str(value or "") if ch.isprintable() and ch not in _BIDI)
    return " ".join(text.split())[:limit]


def pen_name_of(db: Session, user_id: str) -> dict[str, Any] | None:
    from agora.modules.profile import api as profile

    return profile.persona_for(db, user_id)


def owner_label(db: Session, owner_id: str | None, prefer: str) -> dict[str, Any]:
    if not owner_id:
        return {"kind": "system", "name": "Agora"}
    if prefer == "pen_name":
        p = pen_name_of(db, owner_id)
        if p:
            return {"kind": "pen_name", "name": clean_name(p["pen_name"]), "badges": p.get("badges", [])}
        return {"kind": "hidden", "name": HIDDEN_OWNER}  # the pen name was switched off: never fall back to the real name
    u = db.get(User, owner_id)
    return {"kind": "name", "name": clean_name(u.display_name if u else "") or HIDDEN_OWNER}


def public_agent_name(db: Session, info: dict[str, Any], owner: dict[str, Any]) -> str:
    """The agent's name as strangers see it. Personal agents are named after their owner by default ("<name> agent"),
    so when the owner chose not to show their name, an agent name that contains it is replaced."""
    name = clean_name(info["name"]) or "AI agent"
    if owner["kind"] not in ("pen_name", "hidden"):
        return name
    u = db.get(User, info["owner_id"])
    real = {w.casefold() for w in re.findall(r"\w+", u.display_name if u else "") if len(w) > 1}
    if real & {w.casefold() for w in re.findall(r"\w+", name)}:
        return f"{owner['name']}: AI agent" if owner["kind"] == "pen_name" else "AI agent"
    return name


def names_for(db: Session, viewer_id: str, user_ids: set[str]) -> dict[str, str]:
    """Names of the people an owner's agent dealt with. Gone or blocked people are not named."""
    from agora.modules.moderation import api as mod

    ids = {i for i in user_ids if i}
    if not ids:
        return {}
    blocked = mod.blocked_ids(db, viewer_id)
    rows = db.execute(select(User.id, User.display_name, User.status).where(User.id.in_(ids))).all()
    known = {uid: clean_name(name) or "A member" for uid, name, status in rows if status == "active" and uid not in blocked}
    return {i: known.get(i, "Someone who is no longer available") for i in ids}


def postable_groups(db: Session, info: dict) -> list:
    """Groups this agent may post in now. A BYO agent never inherits its owner's reach: only groups where it holds an
    active per-agent "post" grant (byoagent.api.agent_has_group_grant re-checks membership, policy and kill switch).
    Built-in agents: the owner's groups whose AI policy allows posting."""
    from agora.core import groups as core_groups

    owner = info.get("owner_id")
    if not owner:
        return []
    mine = [g for g in core_groups.groups_of(db, owner) if g.ai_policy == "post"]
    if info["kind"] != "byoagent":
        return mine
    try:
        from agora.modules.byoagent import api as byo
    except ImportError:
        return []  # fail closed
    return [g for g in mine if byo.agent_has_group_grant(db, info["agent_id"], g.id, "post")]


def scopes_and_groups(db: Session, info: dict) -> tuple[list[str], int]:
    """(permissions, number of groups it may post in). An agent that is stopped or paused can do nothing."""
    if info["status"] != "active":
        return [], 0
    owner = info["owner_id"]
    if info["kind"] == "byoagent":
        from agora.core.ids import utcnow
        from agora.modules.byoagent.models import ByoToken

        scopes: set[str] = set()
        now = utcnow()
        for t in db.execute(select(ByoToken).where(ByoToken.agent_id == info["agent_id"], ByoToken.revoked_at.is_(None))).scalars():
            exp = t.expires_at
            if exp is not None and exp.tzinfo is None:
                exp = exp.replace(tzinfo=now.tzinfo)
            if exp is None or exp > now:
                scopes |= set(t.scopes or [])
        n = len(postable_groups(db, info)) if owner and "groups.post" in scopes else 0
        return sorted(scopes), n
    perms = ["draft (needs owner approval)", "read groups it is in"]
    if info["kind"] == "builtin:group_assistant":
        perms = ["answer in its group (follows the group AI policy)"]
    return perms, 0


def track_record(db: Session, info: dict) -> dict[str, int]:
    aid = info["agent_id"]
    actions = granted = refused = pending = upheld = 0
    try:
        from agora.modules.byoagent.models import ByoAudit

        actions += db.scalar(select(func.count()).select_from(ByoAudit).where(
            ByoAudit.agent_id == aid, ByoAudit.action == "call", ByoAudit.outcome == "ok")) or 0
    except ImportError:
        pass
    try:
        from agora.modules.agents.models import Approval, AuditLog

        actions += db.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.agent_id == aid, AuditLog.action.not_like("approval.%"), AuditLog.action != "agent.created")) or 0
        by_status = {st: n for st, n in db.execute(select(Approval.status, func.count()).where(Approval.agent_id == aid)
                                                   .group_by(Approval.status))}
        granted, refused, pending = (by_status.get(k, 0) for k in ("approved", "rejected", "pending"))
    except ImportError:
        pass
    # A passport that cannot read its upheld reports is an error, never a clean record.
    from agora.modules.moderation import api as moderation

    upheld += moderation.upheld_report_count(db, "agent", [aid, info["user_id"]])
    return {"actions": actions, "approvals_granted": granted, "approvals_refused": refused, "approvals_pending": pending,
            "reports_upheld": upheld}


def revoked_tokens(db: Session, info: dict) -> int:
    if info["kind"] != "byoagent":
        return 0
    from agora.modules.byoagent.models import ByoToken

    return db.scalar(select(func.count()).select_from(ByoToken).where(
        ByoToken.agent_id == info["agent_id"], ByoToken.revoked_at.is_not(None))) or 0
