"""What each side of a pilot may read. The maker sees counts, and a lab's group name only once it accepted: never who
its members are. The lab sees who the maker is before it agrees to anything."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.models import Group, GroupMember, User

from .matching import UNSEEN, mod, shown_status
from .models import PMCheckin, PMFeedback, PMInvite, PMOptIn, PMPilot
from .service import NOT_ADVICE, invite_for_member

MAX_CHECKINS = 100  # newest shown per lab


def pilot_view(p: PMPilot) -> dict[str, Any]:
    return {"id": p.id, "title": p.title, "tool_description": p.tool_description, "field": p.field, "method": p.method,
            "requirements": p.requirements, "time_needed": p.time_needed, "offers": p.offers, "data_terms": p.data_terms,
            "target_labs": p.target_labs, "window_start": p.window_start, "window_end": p.window_end, "status": p.status,
            "created_at": p.created_at, "statement": NOT_ADVICE}


def feedback_view(fb: PMFeedback) -> dict[str, Any]:
    return {"invite_id": fb.invite_id, "outcome": fb.outcome, "time_saved_hours": fb.time_saved_hours,
            "blockers": fb.blockers, "comments": fb.comments, "publish_verdict": fb.publish_verdict,
            "verdict_text": fb.verdict_text}


def checkin_view(c: PMCheckin) -> dict[str, Any]:
    return {"status": c.status, "hours_spent": c.hours_spent, "note": c.note, "at": c.created_at}


def maker_agreement(inv: PMInvite) -> dict[str, Any] | None:
    """The maker's copy of the signed terms, without who in the lab accepted them."""
    return {k: v for k, v in inv.agreement.items() if k not in ("accepted_by", "lab_group_id")} if inv.agreement else None


def maker_views(db: Session, pilots: list[PMPilot]) -> list[dict[str, Any]]:
    invites = list(db.scalars(select(PMInvite).where(PMInvite.pilot_id.in_([p.id for p in pilots])).order_by(PMInvite.created_at)))
    active = [i for i in invites if i.status in ("accepted", "completed")]
    names = dict(db.execute(select(Group.id, Group.name).where(Group.id.in_([i.group_id for i in active]))).all())
    checks: dict[str, list[dict]] = {}
    for c in db.scalars(select(PMCheckin).where(PMCheckin.invite_id.in_([i.id for i in active])).order_by(PMCheckin.created_at)):
        checks.setdefault(c.invite_id, []).append(checkin_view(c))
    fbs = {f.invite_id: f for f in db.scalars(select(PMFeedback).where(PMFeedback.invite_id.in_([i.id for i in active])))}
    out = []
    for p in pilots:
        own, labs = [i for i in invites if i.pilot_id == p.id], []
        for i in own:
            item: dict[str, Any] = {"invite_id": i.id, "status": shown_status(i)}
            if i.status in ("accepted", "completed"):
                item.update(lab_name=names.get(i.group_id, ""), escrow_deal_id=i.escrow_deal_id, agreement=maker_agreement(i),
                            checkins=checks.get(i.id, [])[-MAX_CHECKINS:],
                            feedback=feedback_view(fbs[i.id]) if i.id in fbs else None)
            labs.append(item)
        counts = {s: sum(1 for i in own if shown_status(i) == s) for s in ("invited", "accepted", "declined", "completed", "expired")}
        out.append({**pilot_view(p), "counts": counts, "labs": labs})
    return out


def _roles(db: Session, user_id: str) -> dict[str, str]:
    return dict(db.execute(select(GroupMember.group_id, GroupMember.role).where(
        GroupMember.user_id == user_id, GroupMember.left_at.is_(None))).all())


def _maker_names(db: Session, viewer_id: str, ids: set[str]) -> dict[str, str]:
    from agora.modules.profile.api import visible_names

    return dict(visible_names(db, ids, viewer_id)) if ids else {}


def inbox(db: Session, user_id: str, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    """Invites to the groups I am in. Waiting ones from makers I can no longer reach are left out before the page is
    cut, so a short page always means the end of the list."""
    roles = _roles(db, user_id)
    mine = (PMInvite.group_id.in_(roles), PMPilot.status != "draft", PMInvite.status.not_in(list(UNSEEN)))
    joined = PMPilot.id == PMInvite.pilot_id
    names = _maker_names(db, user_id, set(db.scalars(select(PMPilot.maker_id).join(PMInvite, joined).where(*mine).distinct())))
    rows = db.execute(select(PMInvite, PMPilot).join(PMPilot, joined).where(
        *mine, PMPilot.maker_id.in_(names) | PMInvite.status.in_(("accepted", "completed"))).order_by(PMInvite.created_at.desc(), PMInvite.id)
        .limit(limit).offset(offset)).all()
    labs = dict(db.execute(select(Group.id, Group.name).where(Group.id.in_({i.group_id for i, _p in rows}))).all())
    return [{"invite_id": i.id, "group_id": i.group_id, "group_name": labs.get(i.group_id, ""), "status": shown_status(i),
             "title": p.title, "i_can_answer": roles[i.group_id] == "admin", "maker_name": names.get(p.maker_id),
             "created_at": i.created_at, "pilot": pilot_view(p)}
            for i, p in rows]


def invite_view(db: Session, invite_id: str, user_id: str) -> dict[str, Any]:
    inv, p = invite_for_member(db, invite_id, user_id)
    names = _maker_names(db, user_id, {p.maker_id})
    m = groups.membership(db, inv.group_id, user_id)
    agreement = {k: v for k, v in inv.agreement.items() if k != "accepted_by"} if inv.agreement else None
    pay = int((p.offers or {}).get("payment_minor", 0) or 0)
    return {"invite_id": inv.id, "status": shown_status(inv), "group_id": inv.group_id,
            "group_name": groups.get_group(db, inv.group_id).name, "i_can_answer": bool(m and m.role == "admin"),
            "maker_id": p.maker_id if p.maker_id in names else None, "maker_name": names.get(p.maker_id),
            "pilot": pilot_view(p), "agreement": agreement, "escrow_deal_id": inv.escrow_deal_id,
            "payment_set_up": None if pay == 0 or inv.agreement is None else inv.escrow_deal_id is not None}


def verdicts(db: Session, viewer_id: str, pilot_id: str | None = None, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    """Verdicts labs chose to publish, newest first. Never the private parts of the feedback."""
    q = (select(PMFeedback, PMPilot, Group.name).join(PMInvite, PMInvite.id == PMFeedback.invite_id)
         .join(PMPilot, PMPilot.id == PMInvite.pilot_id).join(Group, Group.id == PMInvite.group_id)
         .join(User, User.id == PMPilot.maker_id)
         .where(PMFeedback.publish_verdict.is_(True), User.status == "active",
                PMPilot.maker_id.not_in(mod().blocked_ids(db, viewer_id))))
    if pilot_id:
        q = q.where(PMPilot.id == pilot_id)
    return [{"id": fb.id, "title": p.title, "field": p.field, "outcome": fb.outcome, "verdict": fb.verdict_text, "lab": lab,
             "at": fb.updated_at}
            for fb, p, lab in db.execute(q.order_by(PMFeedback.updated_at.desc(), PMFeedback.id).limit(limit).offset(offset))]


def my_labs(db: Session, user_id: str) -> list[dict[str, Any]]:
    """The groups I run, each with its pilot settings."""
    mine = [g for g, role in _roles(db, user_id).items() if role == "admin"]
    opt = {o.group_id: o for o in db.scalars(select(PMOptIn).where(PMOptIn.group_id.in_(mine)))}
    return [{"group_id": g.id, "name": g.name, "enabled": bool(g.id in opt and opt[g.id].enabled),
             "monthly_cap": opt[g.id].monthly_cap if g.id in opt else 2}
            for g in db.scalars(select(Group).where(Group.id.in_(mine), Group.status == "open").order_by(Group.name))]
