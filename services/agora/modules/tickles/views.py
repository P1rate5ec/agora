"""The wire shapes, as one viewer may see them."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups

from . import access, canon, meter, service
from .models import Tickle, TickleCanon, TickleProposal, TickleRevision, TickleVote


def _names(db: Session, ids: set[str], viewer: str | None) -> dict[str, str]:
    from agora.modules.profile import api as profile

    real = sorted(i for i in ids if i and i != "deleted")
    return profile.visible_names(db, real, viewer) if viewer and real else {}


def canon_view(c: TickleCanon, names: dict[str, str] | None = None, hidden: set[str] | frozenset = frozenset(),
               history: list[TickleRevision] | None = None) -> dict[str, Any]:
    concealed = c.author_id in hidden
    return {"id": c.id, "tickle_id": c.tickle_id, "position": c.position, "text": "" if c.removed or concealed else c.text,
            "author_id": None if concealed else c.author_id,
            "author_name": None if concealed else (names or {}).get(c.author_id),
            "by_agent": c.by_agent, "proposal_id": c.proposal_id, "parent_canon_id": c.parent_canon_id,
            "branch_id": c.branch_id, "removed": bool(c.removed), "hidden": concealed, "revision": c.revision,
            "history": [{"revision": r.revision, "text": "" if r.author_id in hidden else r.text,
                         "created_at": r.created_at.isoformat()} for r in (history or [])[:-1]],
            "status": "accepted", "created_at": c.created_at.isoformat()}


def _position(db: Session, p: TickleProposal) -> int | None:
    """Which entry a fork or a rewrite is about (it may be on a page of the canon the reader has not opened)."""
    about = p.replaces_canon_id or p.parent_canon_id
    return db.scalar(select(TickleCanon.position).where(TickleCanon.id == about)) if about else None


def canon_page(db: Session, t: Tickle, user_id: str | None, after: int = 0, limit: int = canon.PAGE) -> dict[str, Any]:
    hidden = access.blocked_ids(db, user_id) if user_id else set()
    rows = canon.entries(db, t.id, after, limit + 1)
    more, rows = len(rows) > limit, rows[:limit]
    names = _names(db, {c.author_id for c in rows} - hidden, user_id)
    return {"items": [canon_view(c, names, hidden, canon.revisions(db, c.id) if c.revision > 1 and not c.removed else None)
                      for c in rows],
            "total": canon.total(db, t.id), "next_after": rows[-1].position if more else None}


def proposal_view(db: Session, p: TickleProposal, t: Tickle | None = None, user_id: str | None = None) -> dict[str, Any]:
    t = t or db.get(Tickle, p.tickle_id)
    ids = access.voters(db, t.group_id) if t else []
    if p.status == "open" or p.final_yes is None:
        yes, no = service.counts(db, p, ids)
        need, members = service.threshold_for(len(ids)), len(ids)
    else:
        yes, no, need, members = p.final_yes, p.final_no, p.final_threshold, p.final_members
    my = None
    if user_id:
        my = db.execute(select(TickleVote.vote).where(TickleVote.proposal_id == p.id,
                                                      TickleVote.user_id == user_id)).scalar_one_or_none()
    member = bool(t and user_id and groups.is_member(db, t.group_id, user_id) and not access.is_agent(db, user_id))
    open_now = p.status == "open" and not service.is_expired(p) and bool(t and t.status == "open")
    return {"id": p.id, "tickle_id": p.tickle_id, "proposer_id": p.proposer_id,
            "proposer_name": _names(db, {p.proposer_id}, user_id).get(p.proposer_id), "by_agent": p.by_agent,
            "text": p.text, "version": service.wording(p), "entry_position": _position(db, p), "parent_canon_id": p.parent_canon_id, "branch_id": p.branch_id,
            "branch_name": p.branch_name or None, "replaces_canon_id": p.replaces_canon_id, "status": p.status,
            "close_reason": p.close_reason or None, "yes": yes, "no": no, "threshold": need, "member_count": members,
            "my_vote": my, "canon_id": p.canon_id, "created_at": p.created_at.isoformat(),
            "expires_at": (service.aware(p.created_at) + timedelta(days=service.EXPIRY_DAYS)).isoformat(),
            "closed_at": p.closed_at.isoformat() if p.closed_at else None,
            "edited_at": p.edited_at.isoformat() if p.edited_at else None,
            "can_vote": member and open_now, "mine": user_id == p.proposer_id,
            "can_remove": bool(user_id and t and p.status != "accepted" and access.is_admin(db, t.group_id, user_id))}


def tickle_view(db: Session, t: Tickle, user_id: str | None = None, full: bool = False) -> dict[str, Any]:
    member = bool(user_id and groups.is_member(db, t.group_id, user_id))
    out: dict[str, Any] = {"id": t.id, "group_id": t.group_id, "title": t.title, "premise": t.premise, "kind": t.kind,
                           "visibility": t.visibility, "status": t.status, "created_by": t.created_by,
                           "created_at": t.created_at.isoformat(), "is_member": member}
    if not full:
        return out
    n = len(access.voters(db, t.group_id))
    page = canon_page(db, t, user_id)
    g = groups.get_group(db, t.group_id)
    archived = t.status != "open" or g.status == "archived"
    out.update(
        canon=page["items"], canon_total=page["total"], canon_next=page["next_after"],
        branches=[{"id": b.id, "name": b.name, "from_canon_id": b.from_canon_id} for b in canon.branches(db, t.id)],
        threshold=service.threshold_for(n), member_count=n, reality_meter=meter.reading(db, t),
        group_name=g.name if member else None, archived=archived,
        can_manage=bool(user_id and access.can_manage(db, t, user_id)),
        can_moderate=bool(user_id and access.is_admin(db, t.group_id, user_id)))
    if t.kind == "scifi_real" and user_id:
        out["my_rating"] = meter.mine(db, t.id, user_id)
        out["evidence"] = meter.evidence_of(db, t, user_id)
    return out
