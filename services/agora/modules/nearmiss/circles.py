"""Trusted circles: a group makes one and invites others; each invited group's own admin decides whether to join."""
from __future__ import annotations

import secrets
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.models import Group
from agora.modules.moderation import api as moderation

from . import access
from .models import NMCircle, NMCircleGroup, NMReport, NMResult, NMSettings

MAX_OWNED = 10
MAX_GROUPS = 30
CANNOT_INVITE = "that group cannot be invited"  # one answer for unknown, closed and blocked


def pool_of(circle_id: str) -> str:
    return f"circle:{circle_id}"


def accepted_circles(db: Session, group_id: str) -> set[str]:
    return set(db.execute(select(NMCircleGroup.circle_id).where(
        NMCircleGroup.group_id == group_id, NMCircleGroup.status == "accepted")).scalars())


def member_groups(db: Session, circle_id: str) -> list[str]:
    return list(db.execute(select(NMCircleGroup.group_id).where(
        NMCircleGroup.circle_id == circle_id, NMCircleGroup.status == "accepted")).scalars())


def _seat(db: Session, circle_id: str, group_id: str) -> NMCircleGroup | None:
    return db.execute(select(NMCircleGroup).where(
        NMCircleGroup.circle_id == circle_id, NMCircleGroup.group_id == group_id)).scalar_one_or_none()


def _owned_circle(db: Session, circle_id: str, user_id: str) -> NMCircle:
    c = db.get(NMCircle, circle_id)
    if c is None or user_id not in access.humans(db, c.owner_group_id):
        raise NotFound("circle not found")
    access.require_admin(db, c.owner_group_id, user_id)
    return c


def create(db: Session, user_id: str, group_id: str, name: str, group_ids: list[str]) -> NMCircle:
    access.require_admin(db, group_id, user_id)
    if not name.strip():
        raise BadRequest("give the circle a name")
    owned = db.execute(select(func.count()).select_from(NMCircle).where(NMCircle.owner_group_id == group_id)).scalar_one()
    if owned >= MAX_OWNED:
        raise Conflict(f"a group can own at most {MAX_OWNED} circles")
    c = NMCircle(name=name.strip()[:120], owner_group_id=group_id, created_by=user_id, group_ids=[],
                 join_code=secrets.token_hex(12))
    db.add(c)
    db.flush()
    db.add(NMCircleGroup(circle_id=c.id, group_id=group_id, status="accepted", invited_by=user_id, answered_by=user_id))
    db.flush()
    for gid in dict.fromkeys(group_ids):
        if gid != group_id:
            invite(db, user_id, c.id, gid)
    return c


def invite(db: Session, user_id: str, circle_id: str, group_id: str) -> None:
    c = _owned_circle(db, circle_id, user_id)
    g = db.get(Group, group_id)
    if g is None or g.status != "open" or not access.may_connect(db, user_id, group_id):
        raise BadRequest(CANNOT_INVITE)
    if _seat(db, c.id, group_id) is not None:
        return
    seats = db.execute(select(func.count()).select_from(NMCircleGroup).where(NMCircleGroup.circle_id == c.id)).scalar_one()
    if seats >= MAX_GROUPS:
        raise Conflict(f"a circle holds at most {MAX_GROUPS} groups")
    if not moderation.allow_action(db, user_id, "nearmiss.invite", 20, 86400):
        raise HTTPException(429, "you have sent too many invitations today")
    try:
        with db.begin_nested():
            db.add(NMCircleGroup(circle_id=c.id, group_id=group_id, status="invited", invited_by=user_id))
    except IntegrityError:
        return
    access.tell_admins(db, group_id, "nearmiss.invite", "Your group is invited to a near-miss circle",
                       "An admin can accept or decline.", "circles")


def respond(db: Session, user_id: str, circle_id: str, group_id: str, accept: bool) -> None:
    access.require_admin(db, group_id, user_id)
    seat = _seat(db, circle_id, group_id)
    if seat is None:
        raise NotFound("invitation not found")
    if seat.status == "accepted":
        if accept:
            return
        raise Conflict("your group is already in this circle: leave it instead")
    if accept:
        seat.status, seat.answered_by = "accepted", user_id
    else:
        db.delete(seat)
    db.flush()


def join_with_code(db: Session, user_id: str, group_id: str, code: str) -> NMCircle:
    """An admin who was given a circle's code joins their group to it: that is their acceptance."""
    access.require_admin(db, group_id, user_id)
    if not moderation.allow_action(db, user_id, "nearmiss.join", 10, 3600):
        raise HTTPException(429, "too many tries; wait an hour")
    code = code.strip().lower()
    c = db.execute(select(NMCircle).where(NMCircle.join_code == code)).scalar_one_or_none() if code else None
    if c is None or not access.may_connect(db, user_id, c.owner_group_id):
        raise NotFound("no circle has that code")
    seat = _seat(db, c.id, group_id)
    if seat is None:
        seats = db.execute(select(func.count()).select_from(NMCircleGroup).where(
            NMCircleGroup.circle_id == c.id)).scalar_one()
        if seats >= MAX_GROUPS:
            raise Conflict("this circle is full")
        seat = NMCircleGroup(circle_id=c.id, group_id=group_id, invited_by="")
        db.add(seat)
        access.tell_admins(db, c.owner_group_id, "nearmiss.joined", "A group joined your near-miss circle",
                           "It used the circle's code.", "circles")
    seat.status, seat.answered_by = "accepted", user_id
    db.flush()
    return c


def new_code(db: Session, user_id: str, circle_id: str) -> str:
    c = _owned_circle(db, circle_id, user_id)
    c.join_code = secrets.token_hex(12)
    db.flush()
    return c.join_code


def _drop_reports(db: Session, *where: Any) -> None:
    ids = list(db.execute(select(NMReport.id).where(*where)).scalars())
    if ids:
        db.execute(delete(NMResult).where(NMResult.report_id.in_(ids)))
        db.execute(delete(NMReport).where(NMReport.id.in_(ids)))


def _unseat(db: Session, circle_id: str, group_id: str) -> None:
    """A group that leaves takes what it shared with the circle with it."""
    _drop_reports(db, NMReport.pool_key == pool_of(circle_id), NMReport.group_id == group_id)
    db.execute(delete(NMCircleGroup).where(NMCircleGroup.circle_id == circle_id, NMCircleGroup.group_id == group_id))
    db.flush()


def leave(db: Session, user_id: str, circle_id: str, group_id: str) -> None:
    access.require_admin(db, group_id, user_id)
    c = db.get(NMCircle, circle_id)
    if c is None or _seat(db, circle_id, group_id) is None:
        raise NotFound("circle not found")
    if c.owner_group_id == group_id:
        raise Conflict("your group made this circle: delete it instead")
    _unseat(db, circle_id, group_id)


def remove(db: Session, user_id: str, circle_id: str, group_id: str) -> None:
    c = _owned_circle(db, circle_id, user_id)
    if group_id == c.owner_group_id or _seat(db, circle_id, group_id) is None:
        raise NotFound("group not found in this circle")
    _unseat(db, circle_id, group_id)


def destroy(db: Session, circle_id: str) -> None:
    _drop_reports(db, NMReport.pool_key == pool_of(circle_id))
    db.execute(delete(NMCircleGroup).where(NMCircleGroup.circle_id == circle_id))
    db.execute(delete(NMCircle).where(NMCircle.id == circle_id))
    db.flush()


def delete_circle(db: Session, user_id: str, circle_id: str) -> None:
    _owned_circle(db, circle_id, user_id)
    destroy(db, circle_id)


def listing(db: Session, user_id: str, group_id: str) -> list[dict[str, Any]]:
    """The circles this group is in or is invited to. Members see who is in; the owner's admins also see who has not
    answered yet and the join code."""
    admin = access.require_member(db, group_id, user_id).role == "admin"
    seats = db.execute(select(NMCircleGroup).where(NMCircleGroup.group_id == group_id)).scalars().all()
    circles = {c.id: c for c in db.execute(select(NMCircle).where(NMCircle.id.in_([s.circle_id for s in seats]))).scalars()}
    every = db.execute(select(NMCircleGroup).where(NMCircleGroup.circle_id.in_(list(circles)))).scalars().all()
    names = dict(db.execute(select(Group.id, Group.name).where(Group.id.in_({s.group_id for s in every}
                            | {c.owner_group_id for c in circles.values()}))).all())
    out = []
    for seat in sorted(seats, key=lambda s: (s.status != "invited", circles[s.circle_id].name)):
        c = circles[seat.circle_id]
        owner = c.owner_group_id == group_id
        shown = [s for s in every if s.circle_id == c.id and (owner or s.status == "accepted")]
        row = {"id": c.id, "name": c.name, "status": seat.status, "owner": owner,
               "owner_name": names.get(c.owner_group_id, ""), "group_ids": [s.group_id for s in shown],
               "groups": sorted(({"group_id": s.group_id, "name": names.get(s.group_id, ""), "status": s.status}
                                 for s in shown), key=lambda x: x["name"])}
        if owner and admin:
            row["join_code"] = c.join_code
        out.append(row)
    return out


def purge_group(db: Session, group_id: str) -> None:
    """A group that is gone: its circles, what it shared, its answers and its place in other circles."""
    for cid in db.execute(select(NMCircle.id).where(NMCircle.owner_group_id == group_id)).scalars().all():
        destroy(db, cid)
    ids = list(db.execute(select(NMReport.id).where(
        (NMReport.group_id == group_id) | (NMReport.pool_key == f"group:{group_id}"))).scalars())
    if ids:
        db.execute(delete(NMResult).where(NMResult.report_id.in_(ids)))
        db.execute(delete(NMReport).where(NMReport.id.in_(ids)))
    db.execute(delete(NMResult).where(NMResult.group_id == group_id))
    db.execute(delete(NMCircleGroup).where(NMCircleGroup.group_id == group_id))
    db.execute(delete(NMSettings).where(NMSettings.group_id == group_id))
    db.flush()
