"""What each person may read of Missing Piece: the author's own requests, the board, and what someone was asked."""
from __future__ import annotations

from datetime import UTC, timedelta

from fastapi import HTTPException
from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.orm import Session

from agora.core import groups, release
from agora.core.errors import NotFound
from agora.core.ids import utcnow
from agora.core.models import Group, User

from . import contact
from .models import MPPing, MPRequest


def paid_available() -> bool:
    """Paid offers need the Deal card (escrow), which is off until payments are activated."""
    return release.is_running("escrow")


EXPIRE_AFTER = timedelta(days=60)


def is_open(req: MPRequest) -> bool:
    """Open and not past its 60 days, whether or not the daily job has closed it yet."""
    at = req.created_at if req.created_at.tzinfo else req.created_at.replace(tzinfo=UTC)
    return req.status == "open" and at > utcnow() - EXPIRE_AFTER


def open_now() -> ColumnElement[bool]:
    return and_(MPRequest.status == "open", MPRequest.created_at > utcnow() - EXPIRE_AFTER)


def slot_of(db: Session, request_id: str, user_id: str) -> MPPing | None:
    return db.execute(select(MPPing).where(MPPing.request_id == request_id, MPPing.user_id == user_id)).scalar_one_or_none()


def ping_of(db: Session, request_id: str, user_id: str) -> MPPing | None:
    """The ask or offer as this person knows it: one that was withheld from them does not exist."""
    row = slot_of(db, request_id, user_id)
    return row if row is not None and row.status != contact.WITHHELD else None


def groups_api():
    try:
        from agora.modules.groups import api
    except ImportError as exc:  # fail closed: nobody joins a group without its own checks
        raise HTTPException(status_code=503, detail="groups are unavailable; try again later") from exc
    return api


def view(req: MPRequest, include_private: bool = False) -> dict:
    d = {"id": req.id, "author_id": req.author_id, "title": req.title, "description": req.description, "skills": req.skills,
         "field": req.field, "offers": [o for o in req.offers or [] if o != "paid" or paid_available()],
         "visibility": req.visibility, "status": "expired" if req.status == "open" and not is_open(req) else req.status, "created_at": req.created_at}
    if include_private:
        d.update(group_id=req.group_id, helper_id=req.helper_id, waves=req.waves, outcome=req.outcome,
                 resolution_note=req.resolution_note, closed_at=req.closed_at)
    return d


def _group_names(db: Session, rows: list[MPRequest], viewer_id: str) -> dict[str, str]:
    """The group a request was posted for, by name: only a listed group or one the viewer is in."""
    ids = {r.group_id for r in rows if r.group_id}
    if not ids:
        return {}
    mine = {g.id for g in groups.groups_of(db, viewer_id)}
    gapi = groups_api()
    return {g.id: g.name for g in db.scalars(select(Group).where(Group.id.in_(ids)))
            if g.id in mine or gapi.is_listed(g, set())}


def _views(db: Session, rows: list[MPRequest], viewer_id: str) -> list[dict]:
    """Requests as someone other than the author sees them; those of people the viewer may not see are left out."""
    names, gnames = contact.shown_to(db, viewer_id, [r.author_id for r in rows]), _group_names(db, rows, viewer_id)
    return [{**view(r), "author_name": names[r.author_id], "group_name": gnames.get(r.group_id or "")}
            for r in rows if r.author_id in names]


def mine_views(db: Session, rows: list[MPRequest], user_id: str) -> list[dict]:
    counts: dict[str, dict[str, int]] = {}
    for rid, status, n in db.execute(select(MPPing.request_id, MPPing.status, func.count()).where(
            MPPing.request_id.in_([r.id for r in rows])).group_by(MPPing.request_id, MPPing.status)):
        counts.setdefault(rid, {})[status] = n
    gnames = _group_names(db, rows, user_id)
    names = contact.shown_to(db, user_id, [r.helper_id for r in rows if r.helper_id])
    out = []
    for r in rows:
        c = counts.get(r.id, {})
        out.append({**view(r, True), "mine": True, "group_name": gnames.get(r.group_id or ""),
                    "helper_name": names.get(r.helper_id or ""), "asked": sum(c.values()), "helping": c.get("helping", 0),
                    "declined": c.get("declined", 0) + c.get("referred", 0) + c.get("withdrawn", 0)})
    return out


def list_mine(db: Session, user_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
    rows = db.execute(select(MPRequest).where(MPRequest.author_id == user_id)
                      .order_by(MPRequest.created_at.desc(), MPRequest.id).limit(limit).offset(offset)).scalars().all()
    return mine_views(db, list(rows), user_id)


def board(db: Session, viewer_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
    hidden = contact.mod().blocked_ids(db, viewer_id) | contact.mod().muted_ids(db, viewer_id)
    q = select(MPRequest).join(User, User.id == MPRequest.author_id).where(
        MPRequest.visibility == "board", open_now(), User.status == "active",
        MPRequest.author_id.not_in(hidden)).order_by(MPRequest.created_at.desc(), MPRequest.id)
    rows = contact.visible_page(lambda at, n: list(db.scalars(q.limit(n).offset(at))),
                                lambda found: _views(db, found, viewer_id), limit, offset)
    mine = dict(db.execute(select(MPPing.request_id, MPPing.status).where(
        MPPing.user_id == viewer_id, MPPing.status != contact.WITHHELD, MPPing.request_id.in_([r["id"] for r in rows]))).all())
    return [{**v, "mine": v["author_id"] == viewer_id, "my_status": mine.get(v["id"])} for v in rows]


def inbox(db: Session, user_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
    """What I was asked, and what I offered to help with. A closed request stays only for those who offered to help."""
    q = select(MPPing, MPRequest).join(MPRequest, MPRequest.id == MPPing.request_id).where(
        MPPing.user_id == user_id, MPPing.status != contact.WITHHELD, open_now() | (MPPing.status == "helping")).order_by(
        MPPing.created_at.desc(), MPPing.id)

    def show(pairs: list) -> list[dict]:
        seen = {v["id"]: v for v in _views(db, [r for _p, r in pairs], user_id)}
        names = contact.shown_to(db, user_id, [p.referred_by for p, _r in pairs if p.referred_by])
        return [{**seen[r.id], **_my_side(p, names)} for p, r in pairs if r.id in seen]

    return contact.visible_page(lambda at, n: list(db.execute(q.limit(n).offset(at)).all()), show, limit, offset)


def _my_side(p: MPPing, names: dict[str, str]) -> dict:
    return {"ping_id": p.id, "why": p.why, "my_status": p.status, "my_note": p.note, "source": p.source,
            "referred_by_name": names.get(p.referred_by or ""), "asked_at": p.created_at}


def get_visible(db: Session, request_id: str, user_id: str) -> dict:
    req = db.get(MPRequest, request_id)
    if req is None:
        raise NotFound("request not found")
    if req.author_id == user_id:
        return mine_views(db, [req], user_id)[0]
    ping = ping_of(db, request_id, user_id)
    allowed = (ping is not None and (is_open(req) or ping.status == "helping")) \
        or (req.visibility == "board" and is_open(req))
    views = _views(db, [req], user_id) if allowed else []
    if not views:
        raise NotFound("request not found")
    out = {**views[0], "mine": False, "my_status": None}
    if ping is not None:
        out.update(_my_side(ping, contact.shown_to(db, user_id, [ping.referred_by] if ping.referred_by else [])))
    return out
