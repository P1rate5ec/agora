"""Who is who on a deposit: roles, who may be named, whether a release could still work (health)."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import GroupMember, User

from .common import aware, vault
from .models import IwvAgent, IwvBeneficiary, IwvDeposit

MAX_OFFERED = 1000
CANNOT_NAME = "you can only name adult members you are connected with"


def agents_of(db: Session, deposit_id: str) -> list[IwvAgent]:
    return list(db.execute(select(IwvAgent).where(IwvAgent.deposit_id == deposit_id)
                           .order_by(IwvAgent.created_at, IwvAgent.id)).scalars())


def agent_row(db: Session, deposit_id: str, user_id: str) -> IwvAgent | None:
    return db.execute(select(IwvAgent).where(IwvAgent.deposit_id == deposit_id,
                                             IwvAgent.user_id == user_id)).scalar_one_or_none()


def beneficiary_rows(db: Session, deposit_id: str) -> list[IwvBeneficiary]:
    return list(db.execute(select(IwvBeneficiary).where(IwvBeneficiary.deposit_id == deposit_id)
                           .order_by(IwvBeneficiary.created_at, IwvBeneficiary.id)).scalars())


def entitled_at(d: IwvDeposit) -> datetime:
    """The day that counts for a licence: when the release process opened (a vanished group cannot renew)."""
    at = (d.trigger or {}).get("at") if d.state in ("release_pending", "releasable", "released") else None
    return aware(datetime.fromisoformat(at)) if at else utcnow()  # type: ignore[return-value]


def is_entitled(d: IwvDeposit, b: IwvBeneficiary) -> bool:
    return bool(b.active) and (b.active_until is None or aware(b.active_until) >= entitled_at(d))  # type: ignore[operator]


def recipients_of(db: Session, d: IwvDeposit) -> list[IwvBeneficiary]:
    return [b for b in beneficiary_rows(db, d.id) if is_entitled(d, b)]


def roles_of(db: Session, d: IwvDeposit, user_id: str) -> list[str]:
    """company (may manage), member (of the group: may check in), agent, arbiter, beneficiary. Empty: a stranger."""
    out: list[str] = []
    if d.group_id:
        m = groups.membership(db, d.group_id, user_id)
        if m is not None:
            out.append("company" if m.role == "admin" else "member")
    elif user_id == d.company_id:
        out.append("company")
    if agent_row(db, d.id, user_id) is not None:
        out.append("agent")
    if d.arbiter_id and user_id == d.arbiter_id:
        out.append("arbiter")
    b = db.execute(select(IwvBeneficiary).where(IwvBeneficiary.deposit_id == d.id,
                                                IwvBeneficiary.user_id == user_id)).scalar_one_or_none()
    if b is not None and is_entitled(d, b):
        out.append("beneficiary")
    return out


def require_role(db: Session, d: IwvDeposit, user_id: str, roles: Iterable[str], why: str) -> list[str]:
    """404 for a stranger (nothing is confirmed), 403 for someone who may see the deposit but not do this."""
    mine = roles_of(db, d, user_id)
    if not mine:
        raise NotFound("deposit not found")
    if not set(roles) & set(mine):
        raise Forbidden(why)
    return mine


def require_company(db: Session, d: IwvDeposit, user_id: str) -> None:
    require_role(db, d, user_id, ("company",), "only the depositor (for a group: its admins) can do this")


def keepers(db: Session, d: IwvDeposit, admins_only: bool = False) -> list[User]:
    """The people whose sign of life counts: every human in the group, or the depositor of a personal deposit."""
    q = select(User).where(User.is_agent.is_(False), User.status != "deleted")
    if d.group_id:
        q = q.join(GroupMember, GroupMember.user_id == User.id).where(GroupMember.group_id == d.group_id,
                                                                      GroupMember.left_at.is_(None))
        if admins_only:
            q = q.where(GroupMember.role == "admin")
    else:
        q = q.where(User.id == d.company_id)
    return list(db.execute(q.order_by(User.id)).scalars())


def keeper_ids(db: Session, d: IwvDeposit, admins_only: bool = False) -> list[str]:
    return [u.id for u in keepers(db, d, admins_only)]


def nameable_ids(db: Session, actor_id: str, user_ids: Iterable[str]) -> set[str]:
    """Those of `user_ids` the actor may name: adults they are connected with, reachable, no block either way."""
    ids = {u for u in user_ids if u}
    if not ids:
        return set()
    from agora.modules.moderation import api as moderation
    from agora.modules.requests import api as requests

    known = set(requests.connections_of(db, actor_id)) - set(moderation.blocked_ids(db, actor_id))
    adults = set(db.execute(select(User.id).where(User.id.in_(ids), User.is_agent.is_(False),
                                                  User.adult_confirmed.is_(True), User.status == "active")).scalars())
    return ids & known & adults & set(moderation.reachable_ids(db, ids))


def check_nameable(db: Session, actor_id: str, user_ids: Iterable[str]) -> None:
    """Every refusal reads the same, so naming cannot be used to find out who exists, who is under 18 or who blocked
    whom."""
    ids = {u for u in user_ids if u}
    if ids - nameable_ids(db, actor_id, ids):
        raise BadRequest(CANNOT_NAME)


def nameable(db: Session, actor_id: str, group_id: str | None) -> list[dict]:
    """The people the set-up form offers: connections who may be named and are not in the group itself."""
    from agora.modules.requests import api as requests

    inside: set[str] = set()
    if group_id:
        inside = set(groups.member_ids(db, group_id))
        if actor_id not in inside:
            raise NotFound("group not found")
    ids = nameable_ids(db, actor_id, requests.connections_of(db, actor_id)) - inside
    rows = db.execute(select(User.id, User.display_name).where(User.id.in_(ids))
                      .order_by(User.display_name, User.id).limit(MAX_OFFERED)).all() if ids else []
    return [{"user_id": i, "display_name": n or "Member"} for i, n in rows]


def keys_for(db: Session, actor_id: str, user_ids: list[str]) -> list[dict]:
    """For the set-up form: may I name them, and which vault key would their key piece be wrapped to?"""
    ok = nameable_ids(db, actor_id, user_ids)
    out = []
    for uid in dict.fromkeys(user_ids):
        fp = current_fingerprint(db, uid) if uid in ok else None
        out.append({"user_id": uid, "can_name": uid in ok, "fingerprint": fp or None,
                    "public_key": vault().public_key(db, uid) if fp else None})
    return out


def check_independent(db: Session, group_id: str | None, company_id: str, agents: list[str], arbiter_id: str | None,
                      recipients: Iterable[str], k: int) -> None:
    inside = set(groups.member_ids(db, group_id)) if group_id else set()
    inside.add(company_id)
    if inside & set(agents):
        raise BadRequest("release agents must be people outside the depositor's group")
    if arbiter_id and arbiter_id in inside:
        raise BadRequest("the arbiter must be someone outside the depositor's group")
    if len(set(agents) & set(recipients)) >= k:
        raise BadRequest("recipients who are also release agents could release it to themselves: "
                         "name more agents who are not recipients")


def current_fingerprint(db: Session, user_id: str) -> str | None:
    """Fingerprint of a member's vault key now; None without one. Vault switched off: "" (cannot be known)."""
    try:
        return vault().key_fingerprint(db, user_id)
    except HTTPException:
        return ""


def agent_ready(db: Session, d: IwvDeposit, a: IwvAgent, status: str | None) -> bool:
    if status != "active":
        return False
    return d.mode != "threshold" or current_fingerprint(db, a.user_id) in ("", a.key_fingerprint)


def statuses(db: Session, user_ids: Iterable[str]) -> dict[str, str]:
    ids = set(user_ids)
    return {i: s for i, s in db.execute(select(User.id, User.status).where(User.id.in_(ids))).all()} if ids else {}


def health(db: Session, d: IwvDeposit, agents: list[IwvAgent] | None = None) -> dict:
    """Could this deposit be released today? broken = no; thin = yes, but one more loss would break it."""
    agents = agents_of(db, d.id) if agents is None else agents
    status = statuses(db, [a.user_id for a in agents])
    ready = [a for a in agents if agent_ready(db, d, a, status.get(a.user_id))]
    reasons = []
    if len(ready) < d.k:
        reasons.append("too_few_agents")
    elif len(ready) == d.k:
        reasons.append("no_spare_agent")
    if len(ready) < len(agents):
        reasons.append("agent_unavailable")
    if not recipients_of(db, d):
        reasons.append("no_recipients")
    level = "broken" if {"too_few_agents", "no_recipients"} & set(reasons) else "thin" if reasons else "ok"
    if d.state == "active" and any(not a.accepted for a in agents):
        reasons.append("agents_not_accepted")  # worth showing, but a named agent can act without accepting first
    return {"level": level, "reasons": reasons, "agents_ready": len(ready), "agents_needed": d.k,
            "agents_named": len(agents)}
