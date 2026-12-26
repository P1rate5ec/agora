"""Trusted circles: a group makes one and invites others; each invited group's own admin decides whether to join."""
from __future__ import annotations

import secrets
import uuid
from datetime import UTC, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group
from agora.modules.moderation import api as moderation

from . import access
from .models import NMCircle, NMCircleGroup, NMReport, NMResult, NMSettings

MAX_OWNED = 10
MAX_GROUPS = 30
CANNOT_INVITE = "that group cannot be invited"  # unknown or closed; a block is never reported (see `invite`)
HERE = ("invited", "accepted")  # seats that hold a place
ASK_AGAIN = timedelta(days=30)  # after a no, and between two notifications to the same group
GONE_TEXT = "A near-miss from a former member"


def pool_of(circle_id: str) -> str:
    return f"circle:{circle_id}"


def accepted_circles(db: Session, group_id: str) -> set[str]:
    return set(db.execute(select(NMCircleGroup.circle_id).where(
        NMCircleGroup.group_id == group_id, NMCircleGroup.status == "accepted")).scalars())


def member_groups(db: Session, circle_id: str) -> list[str]:
    return list(db.execute(select(NMCircleGroup.group_id).where(
        NMCircleGroup.circle_id == circle_id, NMCircleGroup.status == "accepted")).scalars())


def _seats_taken(db: Session, circle_id: str) -> int:
    return db.execute(select(func.count()).select_from(NMCircleGroup).where(
        NMCircleGroup.circle_id == circle_id, NMCircleGroup.status.in_(HERE))).scalar_one()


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
    ok, reasons = moderation.check_text(name)
    if not ok:
        from agora.modules.moderation.api import plain_reasons

        raise BadRequest("name not allowed: " + plain_reasons(reasons))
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
    """Only admins there whom this person may reach hear of it. The inviter is not told when that is nobody: whether an
    invitation "works" must not depend on whom they have blocked."""
    c = _owned_circle(db, circle_id, user_id)
    g = db.get(Group, group_id)
    if g is None or g.status != "open":
        raise BadRequest(CANNOT_INVITE)
    seat = _seat(db, c.id, group_id)
    if seat is not None and seat.status in HERE:
        return
    recent = seat is not None and _recent(seat)
    if seat is not None and seat.status == "declined" and recent:
        raise Conflict(f"that group said no or left; you can ask again {ASK_AGAIN.days} days after that")
    if _seats_taken(db, c.id) >= MAX_GROUPS:
        raise Conflict(f"a circle holds at most {MAX_GROUPS} groups")
    if not moderation.allow_action(db, user_id, "nearmiss.invite", 20, 86400):
        raise HTTPException(429, "you have sent too many invitations today")
    if seat is not None:
        seat.status, seat.invited_by, seat.answered_by = "invited", user_id, ""
        db.flush()
        if recent:  # removed and invited again: it is on their screen, without another notification
            return
    else:
        try:
            with db.begin_nested():
                db.add(NMCircleGroup(circle_id=c.id, group_id=group_id, status="invited", invited_by=user_id))
        except IntegrityError:
            return
    access.tell_admins(db, group_id, "nearmiss.invite", "Your group is invited to a near-miss circle",
                       "An admin can accept or decline.", "circles", by=user_id)


def respond(db: Session, user_id: str, circle_id: str, group_id: str, accept: bool) -> None:
    access.require_admin(db, group_id, user_id)
    seat = _seat(db, circle_id, group_id)
    if seat is None or seat.status not in HERE or _unwelcome(db, seat, user_id):
        raise NotFound("invitation not found")
    if seat.status == "accepted":
        if accept:
            return
        raise Conflict("your group is already in this circle: leave it instead")
    seat.status, seat.answered_by = "accepted" if accept else "declined", user_id
    db.flush()


def _recent(seat: NMCircleGroup) -> bool:
    at = seat.updated_at if seat.updated_at.tzinfo else seat.updated_at.replace(tzinfo=UTC)
    return at > utcnow() - ASK_AGAIN


def _unwelcome(db: Session, seat: NMCircleGroup, viewer_id: str) -> bool:
    """An invitation from someone this viewer blocked (or who blocked them)."""
    return seat.status == "invited" and moderation.is_blocked(db, viewer_id, seat.invited_by)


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
    if seat is None or seat.status not in HERE:
        if _seats_taken(db, c.id) >= MAX_GROUPS:
            raise Conflict("this circle is full")
        if seat is None:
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


def forget_author(db: Session, *where: Any, whole_group: bool) -> None:
    """What waits is deleted. What readers already have stays, with nobody's name on it: a test that vanishes together
    with a person or a group would say whose it was. Only the scrubbed test is kept, the team's own account goes."""
    _drop_reports(db, *where, (NMReport.released_at.is_(None)) | (NMReport.status != "shared"))
    nobody = f"gone:{uuid.uuid4().hex}"
    for r in db.execute(select(NMReport).where(*where)).scalars():
        r.filed_by, r.title = nobody, GONE_TEXT
        r.asked = r.did_wrong = r.why_mattered = ""
        if whole_group:
            r.group_id = nobody
    db.flush()


def _unseat(db: Session, seat: NMCircleGroup, status: str) -> None:
    """The group's waiting tests go with it. Its released tests stay in the circle (the group can still take back each
    one itself), because the ones that vanish when a group goes are the ones it wrote."""
    _drop_reports(db, NMReport.pool_key == pool_of(seat.circle_id), NMReport.group_id == seat.group_id,
                  NMReport.released_at.is_(None))
    seat.status = status
    db.flush()


def leave(db: Session, user_id: str, circle_id: str, group_id: str) -> None:
    access.require_admin(db, group_id, user_id)
    c = db.get(NMCircle, circle_id)
    seat = _seat(db, circle_id, group_id)
    if c is None or seat is None or seat.status not in HERE:
        raise NotFound("circle not found")
    if c.owner_group_id == group_id:
        raise Conflict("your group made this circle: delete it instead")
    _unseat(db, seat, "declined")


def remove(db: Session, user_id: str, circle_id: str, group_id: str) -> None:
    c = _owned_circle(db, circle_id, user_id)
    seat = _seat(db, circle_id, group_id)
    if group_id == c.owner_group_id or seat is None or seat.status not in HERE:
        raise NotFound("group not found in this circle")
    _unseat(db, seat, "removed")
    c.join_code = secrets.token_hex(12)  # the group they removed may know the old one
    db.flush()


def destroy(db: Session, circle_id: str) -> None:
    _drop_reports(db, NMReport.pool_key == pool_of(circle_id))
    db.execute(delete(NMCircleGroup).where(NMCircleGroup.circle_id == circle_id))
    db.execute(delete(NMCircle).where(NMCircle.id == circle_id))
    db.flush()


def delete_circle(db: Session, user_id: str, circle_id: str) -> None:
    _owned_circle(db, circle_id, user_id)
    destroy(db, circle_id)


def listing(db: Session, user_id: str, group_id: str) -> list[dict[str, Any]]:
    """The circles this group is in or is invited to. Members see who is in; an invited group sees who invites it and
    how many are in, not which groups; the owner also sees who has not answered or said no, and its admins the code."""
    admin = access.require_member(db, group_id, user_id).role == "admin"
    seats = [s for s in db.execute(select(NMCircleGroup).where(
        NMCircleGroup.group_id == group_id, NMCircleGroup.status.in_(HERE))).scalars() if not _unwelcome(db, s, user_id)]
    circles = {c.id: c for c in db.execute(select(NMCircle).where(NMCircle.id.in_([s.circle_id for s in seats]))).scalars()}
    every = db.execute(select(NMCircleGroup).where(NMCircleGroup.circle_id.in_(list(circles)))).scalars().all()
    names = dict(db.execute(select(Group.id, Group.name).where(Group.id.in_({s.group_id for s in every}
                            | {c.owner_group_id for c in circles.values()}))).all())
    out = []
    for seat in sorted(seats, key=lambda s: (s.status != "invited", circles[s.circle_id].name)):
        c = circles[seat.circle_id]
        owner = c.owner_group_id == group_id
        joined = [s for s in every if s.circle_id == c.id and s.status == "accepted"]
        shown = joined
        if owner:
            shown = [s for s in every if s.circle_id == c.id and s.status != "removed"]
        elif seat.status == "invited":
            shown = [s for s in joined if s.group_id == c.owner_group_id]
        row = {"id": c.id, "name": c.name, "status": seat.status, "owner": owner,
               "owner_name": names.get(c.owner_group_id, ""), "group_ids": [s.group_id for s in shown], "group_count": len(joined),
               "groups": sorted(({"group_id": s.group_id, "name": names.get(s.group_id, ""), "status": s.status}
                                 for s in shown), key=lambda x: x["name"])}
        if owner and admin:
            row["join_code"] = c.join_code
        out.append(row)
    return out


def purge_group(db: Session, group_id: str) -> None:
    """A group that is gone: its circles, what it shared (see `forget_author`), its name on its answers and its place
    in other circles."""
    for cid in db.execute(select(NMCircle.id).where(NMCircle.owner_group_id == group_id)).scalars().all():
        destroy(db, cid)
    _drop_reports(db, NMReport.pool_key == f"group:{group_id}")
    forget_author(db, NMReport.group_id == group_id, whole_group=True)
    # pass/fail stays without a name: the counts another team sees must not move when a group goes
    db.execute(update(NMResult).where(NMResult.group_id == group_id).values(
        group_id=f"gone:{uuid.uuid4().hex}", reported_by=""))
    db.execute(delete(NMCircleGroup).where(NMCircleGroup.group_id == group_id))
    db.execute(delete(NMSettings).where(NMSettings.group_id == group_id))
    db.flush()
