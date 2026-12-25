"""Opt-ins for private evidence, and removing a person's items from stories (revocation, leaving, erasure)."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, NotFound
from agora.core.models import User

from . import people, service
from .models import MakingofOptIn, MakingofStory

log = logging.getLogger("agora.makingof")

_PREFIX = {"vault": "vault", "deadend": "dead"}


def opt_in(db: Session, user_id: str, group_id: str, kind: str, item_id: str) -> MakingofOptIn:
    groups.require_member(db, group_id, user_id)
    if kind not in _PREFIX:
        raise BadRequest("kind must be vault or deadend")
    if kind == "vault":
        from agora.modules.seal import api as seal_api
        from agora.modules.vault import api as vault_api

        sid = vault_api.entry_seal_id(db, item_id)
        s = seal_api.get_seal(db, sid) if sid else None
        if not s or s["owner_id"] != user_id:
            raise NotFound("vault entry not found")
    else:
        from agora.modules.feed import api as feed_api

        if not any(d["id"] == item_id for d in feed_api.export_user_data(db, user_id)["dead_ends"]):
            raise NotFound("dead end not found")
    row = db.scalar(select(MakingofOptIn).where(
        MakingofOptIn.owner_id == user_id, MakingofOptIn.item_kind == kind, MakingofOptIn.item_id == item_id,
        MakingofOptIn.group_id == group_id))
    if row is None:
        row = MakingofOptIn(owner_id=user_id, item_kind=kind, item_id=item_id, group_id=group_id)
        db.add(row)
        db.flush()
    return row


def my_dead_ends(db: Session, user_id: str) -> list[dict[str, Any]]:
    """The member's own dead ends, newest first (the feed's board mixes them with everyone else's)."""
    try:
        from agora.modules.feed import api as feed_api

        rows = feed_api.export_user_data(db, user_id)["dead_ends"]
    except Exception:  # noqa: BLE001 - a feed that is switched off offers nothing
        log.info("makingof: dead ends unavailable")
        return []
    return [{"id": d["id"], "title": d["title"]} for d in sorted(rows, key=lambda d: d["created_at"], reverse=True)]


def _locked(db: Session, *where: Any) -> list[MakingofStory]:
    """Stories to take something out of, locked in a fixed order: a publish that runs at the same moment is either
    finished (and is then taken down) or has to start over and sees the change."""
    return list(db.scalars(select(MakingofStory).where(*where).order_by(MakingofStory.id).with_for_update()
                           .execution_options(populate_existing=True)))


def _drop(db: Session, st: MakingofStory, item_ids: set[str], names: set[str] = frozenset()) -> None:
    """Remove items, and every line citing them (or naming the person). A published story that quoted them is taken
    down from the feed."""
    lows = {n.casefold() for n in names if n}

    def hit(c: dict[str, Any]) -> bool:
        return bool(item_ids & set(c["refs"])) or any(n in c["text"].casefold() for n in lows)

    changed = any(hit(c) for c in st.claims)
    if changed and st.status == "published":
        service.retract(db, st)
    st.timeline = [i for i in st.timeline if i["id"] not in item_ids]
    st.claims = [c for c in st.claims if not hit(c)]
    st.rejected_claims = []
    if any(n in st.title.casefold() for n in lows):
        st.title = "A story from our group"
        changed = True
    if (changed or item_ids) and st.status in service.EDITABLE:
        st.approvals, st.status = [], "draft"


def opt_out(db: Session, user_id: str, group_id: str, kind: str, item_id: str) -> int:
    """Revoke: the item leaves this group's stories, and a published story that used it is taken down."""
    rows = list(db.scalars(select(MakingofOptIn).where(
        MakingofOptIn.owner_id == user_id, MakingofOptIn.item_kind == kind, MakingofOptIn.item_id == item_id,
        MakingofOptIn.group_id == group_id)))
    for r in rows:
        db.delete(r)
    if rows:
        key = f"{_PREFIX[kind]}:{item_id}"
        for st in _locked(db, MakingofStory.group_id == group_id):
            if any(i["id"] == key for i in st.timeline):
                _drop(db, st, {key})
    db.flush()
    return len(rows)


def left_group(db: Session, group_id: str, user_id: str) -> None:
    for o in db.scalars(select(MakingofOptIn).where(MakingofOptIn.owner_id == user_id,
                                                    MakingofOptIn.group_id == group_id)).all():
        opt_out(db, user_id, group_id, o.item_kind, o.item_id)


def _involved(st: MakingofStory, user_id: str) -> bool:
    return (user_id in (st.required_approvers or []) or user_id in (st.approvals or []) or st.created_by == user_id
            or st.published_by == user_id or any(i["owner_id"] == user_id for i in st.timeline))


def export(db: Session, user_id: str) -> dict[str, Any]:
    opts = db.scalars(select(MakingofOptIn).where(MakingofOptIn.owner_id == user_id)).all()
    out = []
    for s in db.scalars(select(MakingofStory)):
        if not _involved(s, user_id):
            continue
        row: dict[str, Any] = {"id": s.id, "group_id": s.group_id, "status": s.status,
                               "my_items": [{"at": i["at"], "label": i["label"]} for i in s.timeline
                                            if i["owner_id"] == user_id],
                               "approved_by_me": user_id in (s.approvals or []),
                               "my_note": next((d["note"] for d in s.declined or [] if d["user_id"] == user_id), None)}
        if s.created_by == user_id or user_id in (s.required_approvers or []):
            row |= {"title": s.title, "claims": s.claims}
        out.append(row)
    return {"optins": [{"item_kind": o.item_kind, "item_id": o.item_id, "group_id": o.group_id} for o in opts],
            "stories": out}


def erase(db: Session, user_id: str) -> None:
    db.execute(delete(MakingofOptIn).where(MakingofOptIn.owner_id == user_id))
    user = db.get(User, user_id)
    ids = [st.id for st in db.scalars(select(MakingofStory))
           if _involved(st, user_id) or user_id in people.named_in(db, st.group_id, " ".join(c["text"] for c in st.claims))]
    for st in _locked(db, MakingofStory.id.in_(ids)):
        mine = [i for i in st.timeline if i["owner_id"] == user_id]
        names = {i["who"] for i in mine if i["who"] and i["who"] != "a member"}
        if user is not None and len((user.display_name or "").split()) >= 2:
            names.add(user.display_name)
        _drop(db, st, {i["id"] for i in mine}, names)
        st.required_approvers = [u for u in st.required_approvers if u != user_id]
        st.approvals = [u for u in st.approvals if u != user_id]
        st.declined = [d for d in st.declined or [] if d["user_id"] != user_id]
        st.created_by = "" if st.created_by == user_id else st.created_by
        if st.published_by == user_id:
            if st.status == "published":
                service.retract(db, st)
            st.published_by = ""
    db.flush()
