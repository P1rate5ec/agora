"""What a story looks like to one viewer: names they may see, what is being waited for, what they can do now."""
from __future__ import annotations

from typing import Any

from sqlalchemy import String, and_, cast, or_, select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.models import Group, User

from . import service
from .models import MakingofStory


def _names(db: Session, ids: set[str], viewer_id: str) -> dict[str, str]:
    me = db.get(User, viewer_id)
    own = {viewer_id: me.display_name} if me and me.display_name else {}  # visible_names leaves the viewer out
    try:
        from agora.modules.profile import api as profile_api

        return {**profile_api.visible_names(db, ids, viewer_id), **own}
    except Exception:  # noqa: BLE001
        return own


def _can(st: MakingofStory, viewer_id: str, role: str | None) -> dict[str, bool]:
    member, open_ = role is not None, st.status in service.EDITABLE
    needed = viewer_id in st.required_approvers
    approved = viewer_id in st.approvals
    return {
        "edit": member and open_,
        "redraft": member and open_,
        "approve": needed and open_ and not approved,
        "decline": needed and open_,
        "publish": member and needed and st.status == "approved",
        "keep_private": member and st.status != "published" and st.status != "private",
        "reopen": member and st.status in ("private", "retracted"),
        "unpublish": st.status == "published" and (needed or role == "admin"),
        "delete": member and st.status != "published" and (st.created_by == viewer_id or role == "admin"),
    }


def view(db: Session, st: MakingofStory, viewer_id: str) -> dict[str, Any]:
    m = groups.membership(db, st.group_id, viewer_id)
    refs = {i["id"]: i["ref"] for i in st.timeline}
    cited = {r for c in st.claims for r in c["refs"]}
    # someone who left sees the story and the evidence it cites, nothing else of the group's record
    items = st.timeline if m else [i for i in st.timeline if i["id"] in cited]
    declined = {d["user_id"]: d.get("note", "") for d in st.declined or []}
    ids = set(st.required_approvers) | ({st.created_by} if st.created_by else set())
    names = _names(db, ids, viewer_id)
    persons = [{"user_id": u, "name": names.get(u) or "A member", "me": u == viewer_id,
                "approved": u in st.approvals, "declined": u in declined, "note": declined.get(u, "")}
               for u in st.required_approvers]
    group = db.get(Group, st.group_id)
    meta = st.meta or {}
    return {
        "id": st.id, "group_id": st.group_id, "group_name": group.name if group else "", "title": st.title,
        "manuscript_id": st.manuscript_id, "status": st.status, "draft_source": st.draft_source,
        "ai_note": meta.get("ai_note", ""), "missing_sources": meta.get("missing", []), "version": service.version(st),
        "claims": [{"text": c["text"], "refs": [refs.get(r, r) for r in c["refs"]]} for c in st.claims],
        "timeline": items, "rejected_claims": st.rejected_claims if m else [],
        "required_approvers": st.required_approvers, "approvals": st.approvals, "people": persons,
        "status_ids": st.status_ids, "notice": service.notice(st), "preview": service.story_text(st),
        "can": _can(st, viewer_id, m.role if m else None),
        "created_at": st.created_at.isoformat() if st.created_at else None,
    }


def summaries(db: Session, viewer_id: str, group_id: str | None) -> list[dict[str, Any]]:
    mine = {g.id for g in groups.groups_of(db, viewer_id)}
    if group_id:
        where = MakingofStory.group_id == group_id
    else:  # my groups, plus stories elsewhere that need me (I may have left): filtered here, before the limit
        needs_me = cast(MakingofStory.required_approvers, String).contains(f'"{viewer_id}"', autoescape=True)
        where = or_(MakingofStory.group_id.in_(mine),
                    and_(MakingofStory.status.in_(("draft", "approved", "published")), needs_me))
    out = []
    names: dict[str, str] = {}
    for st in db.scalars(select(MakingofStory).where(where).order_by(MakingofStory.created_at.desc()).limit(100)):
        waiting = [u for u in st.required_approvers if u not in st.approvals]
        if st.group_id not in names:
            group = db.get(Group, st.group_id)
            names[st.group_id] = group.name if group else ""
        out.append({"id": st.id, "group_id": st.group_id, "group_name": names[st.group_id], "title": st.title,
                    "status": st.status, "waiting_count": len(waiting) if st.status == "draft" else 0,
                    "waiting_for_me": st.status == "draft" and viewer_id in waiting,
                    "created_at": st.created_at.isoformat() if st.created_at else None})
    return out
