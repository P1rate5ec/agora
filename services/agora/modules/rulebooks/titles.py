"""Titles whose owners came from a rulebook: who is told, who objects, and what a member sees."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify
from agora.core.release_gate import FeatureUnavailable

from . import service
from .models import Objection, RuledTitle
from .people import names

PAGE = 20


def record(db: Session, title_id: str) -> None:
    """On `ipregistry.title_created`: remember a rulebook title and tell the members they have a window."""
    from agora.modules.ipregistry import api as ip_api

    t = ip_api.get_title(db, title_id)
    rb = (t or {}).get("rulebook") or {}
    if not t or not t.get("group_id") or not rb.get("rulebook_id"):
        return
    if db.scalars(select(RuledTitle).where(RuledTitle.title_id == title_id)).first():
        return
    db.add(RuledTitle(title_id=title_id, group_id=t["group_id"], rulebook_id=rb["rulebook_id"]))
    db.flush()
    for uid in groups.member_ids(db, t["group_id"], humans_only=True):
        if uid != t["created_by"]:
            notify(db, uid, "rulebooks.title_registered", "Check the shares on a new title",
                   "Your group's rulebook set them. You can object for a limited time.",
                   service.link(t["group_id"], title_id=title_id))


def _title_for_member(db: Session, title_id: str, user_id: str) -> dict:
    """The title, locked against concurrent objections. Missing and not-yours look the same."""
    from agora.modules.ipregistry import api as ip_api

    mine = db.scalars(select(RuledTitle).where(RuledTitle.title_id == title_id)).first()
    if mine is not None:
        service.lock_group(db, mine.group_id)  # before the title is read, so its status is current
    t = ip_api.get_title(db, title_id)
    if t is None or not t.get("group_id") or not groups.is_member(db, t["group_id"], user_id):
        raise NotFound("title not found")
    if mine is None:
        service.lock_group(db, t["group_id"])
    return t


def _own(db: Session, title_id: str, user_id: str) -> Objection | None:
    return db.scalars(select(Objection).where(Objection.title_id == title_id, Objection.user_id == user_id)
                      .execution_options(populate_existing=True)).first()


def window_open(until: str | None, now: datetime | None = None) -> bool:
    """The last instant of the window still counts."""
    return bool(until) and (now or utcnow()) <= service.aware(datetime.fromisoformat(until))


def object_to(db: Session, title_id: str, user_id: str, reason: str, now: datetime) -> dict:
    from agora.modules.ipregistry import api as ip_api

    t = _title_for_member(db, title_id, user_id)
    until = (t.get("rulebook") or {}).get("objection_until")
    if not until:
        raise Conflict("this title's owners were not set by a rulebook")
    if not window_open(until, now):
        raise Conflict("the objection window has closed; open a dispute instead")
    reason = reason.strip()
    if not reason:
        raise Conflict("say why you object")
    service.check_text(reason)
    row = _own(db, title_id, user_id)
    if row is not None and row.withdrawn_at is None:
        raise Conflict("you already objected to this title")
    if row is None:
        db.add(Objection(group_id=t["group_id"], title_id=title_id, user_id=user_id, reason=reason))
    else:
        row.reason, row.withdrawn_at = reason, None
    db.flush()
    opened = False
    if t["status"] != "disputed":  # one dispute per title; later objections are recorded beside it
        try:
            with db.begin_nested():
                t = ip_api.dispute_title(db, title_id, user_id, f"Objection to rulebook defaults: {reason}")
            opened = True
        except BadRequest:  # e.g. the objector is the only party: keep the objection, tell the admins
            t = ip_api.get_title(db, title_id) or t
    admins = [u for u in groups.member_ids(db, t["group_id"], humans_only=True)
              if (m := groups.membership(db, t["group_id"], u)) and m.role == "admin"]
    listed = {o["user_id"] for o in t["owners"] if o.get("user_id")} | {t["created_by"]}
    for uid in (listed | set(admins)) - {user_id}:
        if groups.is_member(db, t["group_id"], uid):
            notify(db, uid, "rulebooks.objection", "Someone objected to a title's default shares", "",
                   service.link(t["group_id"], title_id=title_id))
    return {**t, "dispute_opened": opened}


def withdraw(db: Session, title_id: str, user_id: str) -> dict:
    """Takes your objection back. A dispute it opened stays in governance until it is resolved there."""
    t = _title_for_member(db, title_id, user_id)
    row = _own(db, title_id, user_id)
    if row is None or row.withdrawn_at is not None:
        raise NotFound("you have no open objection on this title")
    row.withdrawn_at = utcnow()
    db.flush()
    return t


def listing(db: Session, group_id: str, viewer_id: str, offset: int = 0) -> dict:
    """This group's rulebook titles, newest first, a page at a time."""
    from agora.modules.ipregistry import api as ip_api

    where = RuledTitle.group_id == group_id
    total = db.scalar(select(func.count()).select_from(RuledTitle).where(where)) or 0
    rows = db.scalars(select(RuledTitle).where(where).order_by(RuledTitle.created_at.desc(), RuledTitle.id)
                      .offset(offset).limit(PAGE)).all()
    try:
        titles = [t for t in (ip_api.get_title(db, r.title_id, viewer_id) for r in rows) if t]
    except FeatureUnavailable:
        return {"available": False, "items": [], "total": 0, "page_size": PAGE}
    objections = db.scalars(select(Objection).where(Objection.title_id.in_([t["id"] for t in titles]))
                            .order_by(Objection.created_at)).all() if titles else []
    who = names(db, viewer_id, [o.user_id for o in objections]
                + [o.get("user_id") for t in titles for o in t["owners"]]
                + [u for t in titles for u in [t["created_by"], *t["contributor_ids"], *t["awaiting_cosign"]]])
    items = []
    for t in titles:
        rb = t.get("rulebook") or {}
        mine = [o for o in objections if o.title_id == t["id"]]
        items.append({
            "id": t["id"], "title": t["title"], "item_kind": t["item_kind"], "status": t["status"],
            "created_at": t["created_at"], "created_by_name": who.get(t["created_by"], ""),
            "version": rb.get("version"), "objection_until": rb.get("objection_until"),
            "window_open": window_open(rb.get("objection_until")), "dispute_id": t["dispute_id"],
            "owners": [{"user_id": o.get("user_id"), "share_bps": o["share_bps"],
                        "name": who.get(o["user_id"], "") if o.get("user_id") else o.get("name", "")}
                       for o in t["owners"]],
            "contributors": [who.get(u, "") for u in t["contributor_ids"]],
            "awaiting_cosign": [who.get(u, "") for u in t["awaiting_cosign"]],
            "my_objection": any(o.user_id == viewer_id and o.withdrawn_at is None for o in mine),
            "objections": [{"id": o.id, "name": who.get(o.user_id, ""), "mine": o.user_id == viewer_id, "reason": o.reason,
                            "at": o.created_at.isoformat(), "withdrawn": o.withdrawn_at is not None} for o in mine],
        })
    return {"available": True, "items": items, "total": total, "page_size": PAGE}
