"""Standing Terms: a card of what other people's agents may ask a member, a group or a member's agent for."""
from __future__ import annotations

import math
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.errors import BadRequest, Forbidden, NotFound
from agora.core.models import Group, GroupMember, User

from . import identity, purposes
from .models import StandingTerms
from .upsert import get_or_create

KINDS = ("user", "group", "agent")
MAX_OFFERS = 20
NOTICE = "A card of what outside agents may ask for. It is not a contract; Agora holds no money. Paid requests go through escrow."


def _clean_limits(limits: Any) -> dict[str, Any]:
    if not isinstance(limits, dict) or len(limits) > 10:
        raise BadRequest("limits must be a small object")
    if any(isinstance(v, float) and not math.isfinite(v) or isinstance(v, int) and abs(v) > 10**12 for v in limits.values()):
        raise BadRequest("a limit is out of range")
    return {str(k)[:40]: (v if isinstance(v, (int, float, bool)) else str(v)[:100]) for k, v in limits.items()}


def _clean_offer(o: Any) -> dict[str, Any]:
    if not isinstance(o, dict):
        raise BadRequest("each offer must be an object")
    rt = str(o.get("request_type") or "").strip()[:64]
    price = o.get("price_minor", 0)
    hours = o.get("response_hours", 72)
    if not rt:
        raise BadRequest("request_type required")
    if isinstance(price, bool) or not isinstance(price, int) or not 0 <= price <= 10**9:
        raise BadRequest("price_minor must be an integer >= 0 (0 = free)")
    if isinstance(hours, bool) or not isinstance(hours, int) or not 1 <= hours <= 24 * 90:
        raise BadRequest("response_hours must be 1 to 2160")
    currency = str(o.get("currency") or "CAD").strip().upper()
    if not purposes.CURRENCY.match(currency):
        raise BadRequest("currency must be a three-letter code such as USD")
    description = str(o.get("description") or "").strip()[:500]
    from agora.modules.moderation import api as mod

    allowed, reasons = mod.check_text(f"{rt}\n{description}")
    if not allowed:
        from agora.modules.moderation.api import plain_reasons

        raise BadRequest("this text is not allowed: " + plain_reasons(reasons))
    return {"request_type": rt, "description": description, "price_minor": price, "currency": currency, "response_hours": hours,
            "limits": _clean_limits(o.get("limits") or {})}


def _require_may_publish(db: Session, user_id: str, kind: str, subject_id: str) -> None:
    if kind == "user":
        if subject_id != user_id:
            raise NotFound("not found")
    elif kind == "group":
        core_groups.require_group_admin(db, subject_id, user_id)
    elif kind == "agent":
        identity.owned(db, user_id, subject_id)
    else:
        raise BadRequest("kind must be user, group or agent")


def publish(db: Session, user_id: str, kind: str, subject_id: str, offers: list[Any]) -> dict[str, Any]:
    _require_may_publish(db, user_id, kind, subject_id)
    if not _subject_is_live(db, kind, subject_id):
        raise BadRequest("this group is closed" if kind == "group" else "this agent has been stopped")
    if not offers:
        raise BadRequest("add at least one offer")
    if len(offers) > MAX_OFFERS:
        raise BadRequest(f"at most {MAX_OFFERS} offers")
    clean = [_clean_offer(o) for o in offers]
    publisher = db.get(User, user_id)
    if any(o["price_minor"] for o in clean) and not (publisher is not None and publisher.adult_confirmed):
        raise Forbidden("asking for money is for members 18 or older")
    row = get_or_create(db, StandingTerms, {"subject_kind": kind, "subject_id": subject_id}, {"published_by": user_id})
    row.offers, row.enabled, row.published_by = clean, True, user_id
    db.flush()
    return _out(row)


def withdraw(db: Session, user_id: str, kind: str, subject_id: str) -> None:
    _require_may_publish(db, user_id, kind, subject_id)
    row = _row(db, kind, subject_id)
    if row is not None:
        row.enabled = False
        db.flush()


def _row(db: Session, kind: str, subject_id: str) -> StandingTerms | None:
    return db.execute(select(StandingTerms).where(StandingTerms.subject_kind == kind,
                                                  StandingTerms.subject_id == subject_id)).scalar_one_or_none()


def _out(row: StandingTerms) -> dict[str, Any]:
    return {"subject_kind": row.subject_kind, "subject_id": row.subject_id, "offers": row.offers,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None, "notice": NOTICE}


def _subject_is_live(db: Session, kind: str, subject_id: str) -> bool:
    """A card disappears with its subject: a closed group, a stopped agent, a member who left, is away or is banned."""
    if kind == "group":
        g = db.get(Group, subject_id)
        return g is not None and g.status == "open"
    if kind == "agent":
        info = identity.resolve(db, subject_id)
        return info is not None and info["status"] == "active"
    u = db.get(User, subject_id)
    return u is not None and u.status == "active" and not u.is_agent


def get(db: Session, kind: str, subject_id: str) -> dict[str, Any] | None:
    row = _row(db, kind, subject_id) if kind in KINDS else None
    return _out(row) if row is not None and row.enabled and _subject_is_live(db, kind, subject_id) else None


def _person_behind(db: Session, user_id: str) -> str:
    """The human a principal answers to, so that blocking someone also stops their AI agent."""
    u = db.get(User, user_id)
    if u is None or not u.is_agent:
        return user_id
    if u.owner_user_id:
        return u.owner_user_id
    agent_id = identity.agent_id_for_user(db, user_id)
    info = identity.resolve(db, agent_id) if agent_id else None
    return (info or {}).get("owner_id") or user_id


def get_for(db: Session, viewer_id: str, kind: str, subject_id: str) -> dict[str, Any]:
    """The published card. "Not published", "no such subject" and "blocked" are the same answer."""
    t = get(db, kind, subject_id)
    if t is not None and kind != "group":
        info = identity.resolve(db, subject_id) if kind == "agent" else None
        person = str(info["owner_id"] or "") if info else subject_id
        if person and any(identity.is_blocked(db, v, person) for v in {viewer_id, _person_behind(db, viewer_id)} if v != person):
            t = None
    if t is None:
        raise NotFound("no standing terms")
    return t


def mine(db: Session, user_id: str) -> list[dict[str, Any]]:
    """Everything this member can publish terms for, with the card if there is one (also a withdrawn one, to reuse)."""
    me = db.get(User, user_id)
    subjects = [("user", user_id, me.display_name if me else "")]
    subjects += [("agent", i["agent_id"], i["name"]) for i in identity.agents_of(db, user_id) if i["status"] == "active"]
    groups = db.execute(select(Group.id, Group.name).join(GroupMember, GroupMember.group_id == Group.id).where(
        GroupMember.user_id == user_id, GroupMember.left_at.is_(None), GroupMember.role == "admin", Group.status == "open")
        .order_by(Group.name, Group.id).limit(200)).all()
    subjects += [("group", gid, name) for gid, name in groups]
    rows = {(t.subject_kind, t.subject_id): t for t in db.execute(select(StandingTerms).where(
        StandingTerms.subject_id.in_([s[1] for s in subjects]))).scalars()}
    out = []
    for kind, sid, name in subjects:
        t = rows.get((kind, sid))
        out.append({"subject_kind": kind, "subject_id": sid, "name": name, "published": bool(t and t.enabled),
                    "offers": t.offers if t else [], "updated_at": t.updated_at if t else None})
    return out
