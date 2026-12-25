"""Seats: invite (by one-time link, or one of your connections), accept, change role, remove, leave, transfer."""
from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import service as S
from .billing import limits
from .models import BusinessInterest, BusinessOrg, BusinessSeat
from .safety import aware, blocked, lock_org, lock_user

INVITE_DAYS = 14
NOT_INVITABLE = "you can invite one of your connections, or share an invite link instead"
ROLES = ("admin", "member")


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _expired(seat: BusinessSeat) -> bool:
    created = aware(seat.created_at)
    return bool(seat.code_hash and created and utcnow() - created > timedelta(days=INVITE_DAYS))


def _room(db: Session, org: BusinessOrg) -> None:
    seats = db.scalars(select(BusinessSeat).where(BusinessSeat.org_id == org.id)).all()
    for s in [s for s in seats if _expired(s)]:
        db.delete(s)
    if sum(not _expired(s) for s in seats) >= limits(org)["seats"]:
        raise Conflict("seat limit for this plan reached")


def _new_seat_guard(db: Session, slug: str, by: str, role: str) -> BusinessOrg:
    org = S.seat_org(db, slug, by, admin=True)
    if role not in ROLES:
        raise BadRequest("role must be admin or member")
    org = lock_org(db, org.id) or org
    if role == "admin" and S.require_seat(db, org.id, by).role != "owner":
        raise Forbidden("only the owner can invite admins")
    return org


def _connected(db: Session, a: str, b: str) -> bool:
    try:
        from agora.modules.requests import api as req
        return req.are_connected(db, a, b)
    except ImportError:
        return False


def invite(db: Session, slug: str, by: str, user_id: str, role: str = "member") -> BusinessSeat:
    """One of the inviter's own connections. Every refusal reads the same, so ids cannot be probed."""
    org = _new_seat_guard(db, slug, by, role)
    if db.scalar(select(BusinessSeat.id).where(BusinessSeat.org_id == org.id, BusinessSeat.user_id == user_id)):
        raise Conflict("already invited")
    user = db.get(User, user_id)
    if (user is None or user.is_agent or user.status != "active" or blocked(db, by, user_id)
            or not _connected(db, by, user_id)):
        raise BadRequest(NOT_INVITABLE)
    _room(db, org)
    seat = BusinessSeat(org_id=org.id, user_id=user_id, role=role)
    db.add(seat)
    db.flush()
    notify(db, user_id, "business.seat_invite", f"{org.name} invited you to a seat",
           "Accept or decline on the Business page.", {"seat_id": seat.id, "org": org.slug})
    return seat


def invite_link(db: Session, slug: str, by: str, role: str = "member") -> tuple[BusinessSeat, str]:
    org = _new_seat_guard(db, slug, by, role)
    _room(db, org)
    code = secrets.token_urlsafe(24)
    seat = BusinessSeat(org_id=org.id, user_id="", role=role, code_hash=_hash(code))
    db.add(seat)
    db.flush()
    return seat, code


def _by_code(db: Session, code: str) -> tuple[BusinessSeat, BusinessOrg]:
    seat = db.execute(select(BusinessSeat).where(BusinessSeat.code_hash == _hash(code))
                      .execution_options(populate_existing=True)).scalar_one_or_none() if code else None
    org = db.get(BusinessOrg, seat.org_id) if seat else None
    if seat is None or seat.user_id or _expired(seat) or org is None or org.status != "active":
        raise NotFound("this invite link is not valid any more; ask for a new one")
    return seat, org


def peek(db: Session, code: str) -> dict[str, Any]:
    seat, org = _by_code(db, code)
    return {"org": org.name, "slug": org.slug, "role": seat.role}


def _joined(db: Session, seat: BusinessSeat) -> None:
    """A colleague must not be linkable to a pen name: their raised hands on this organisation are withdrawn."""
    for h in db.scalars(select(BusinessInterest).where(BusinessInterest.org_id == seat.org_id,
                                                       BusinessInterest.user_id == seat.user_id)):
        h.status, h.note = "withdrawn", ""
    seat.accepted, seat.code_hash = True, ""


def _cancel_links(db: Session, org_id: str) -> None:
    """Somebody who made invite links is no longer an admin: a link kept aside must not let them (or a friend) in."""
    for s in db.scalars(select(BusinessSeat).where(BusinessSeat.org_id == org_id, BusinessSeat.user_id == "")):
        db.delete(s)


def _within_plan(db: Session, org: BusinessOrg) -> None:
    """The invite may be older than the plan: a smaller plan has no room for it any more."""
    taken = db.scalar(select(func.count()).select_from(BusinessSeat).where(
        BusinessSeat.org_id == org.id, BusinessSeat.accepted.is_(True))) or 0
    if taken >= limits(org)["seats"]:
        raise Conflict("the team is full; ask the organisation to make room")


def redeem(db: Session, code: str, user_id: str) -> dict[str, Any]:
    _seat, org = _by_code(db, code)
    lock_org(db, org.id)  # always the organisation first: whoever changes the team holds this same lock
    seat, org = _by_code(db, code)  # used or cancelled while we waited
    _within_plan(db, org)
    if db.scalar(select(BusinessSeat.id).where(BusinessSeat.org_id == org.id, BusinessSeat.user_id == user_id)):
        raise Conflict("you already have a seat or an invite in this organisation")
    seat.user_id = user_id
    _joined(db, seat)
    db.flush()
    return {"slug": org.slug, "org": org.name, "role": seat.role}


def answer(db: Session, seat_id: str, user_id: str, accept: bool) -> dict[str, Any]:
    seat = db.get(BusinessSeat, seat_id)
    if seat is None or seat.user_id != user_id:
        raise NotFound("invite not found")
    if accept:
        org = S.get_org(db, seat.org_id)
        org = lock_org(db, org.id) or org
        seat = db.get(BusinessSeat, seat_id, populate_existing=True)  # taken back while we waited
        if seat is None:
            raise NotFound("invite not found")
        if not seat.accepted:
            _within_plan(db, org)
        _joined(db, seat)
        db.flush()
        return {"seat_id": seat.id, "accepted": True}
    if seat.role == "owner":
        raise BadRequest("owners transfer ownership before leaving")
    if seat.role == "admin" and seat.accepted:
        lock_org(db, seat.org_id)
        _cancel_links(db, seat.org_id)
    db.delete(seat)
    db.flush()
    return {"seat_id": seat_id, "accepted": False}


def _display_name(db: Session, user_id: str) -> str:
    u = db.get(User, user_id)
    return (u.display_name if u else "") or "Agora member"


def seats(db: Session, slug: str, user_id: str) -> list[dict[str, Any]]:
    """For colleagues only."""
    org = S.seat_org(db, slug, user_id, active=False)
    rows = db.scalars(select(BusinessSeat).where(BusinessSeat.org_id == org.id).order_by(BusinessSeat.created_at))
    return [{"seat_id": s.id, "role": s.role, "accepted": s.accepted, "you": s.user_id == user_id,
             "link": not s.user_id, "name": _display_name(db, s.user_id) if s.user_id else "Unused invite link"}
            for s in rows if not _expired(s)]


def _seat(db: Session, org: BusinessOrg, seat_id: str) -> BusinessSeat:
    seat = db.get(BusinessSeat, seat_id)
    if seat is None or seat.org_id != org.id:
        raise NotFound("seat not found")
    return seat


def set_role(db: Session, slug: str, by: str, seat_id: str, role: str) -> BusinessSeat:
    org = S.seat_org(db, slug, by)
    lock_org(db, org.id)
    if S.require_seat(db, org.id, by).role != "owner":
        raise Forbidden("only the owner can change roles")
    seat = _seat(db, org, seat_id)
    if role not in ROLES or seat.role == "owner":
        raise BadRequest("role must be admin or member; use transfer to change the owner")
    if seat.role == "admin" and role != "admin":
        _cancel_links(db, org.id)
    seat.role = role
    db.flush()
    return seat


def remove(db: Session, slug: str, by: str, seat_id: str) -> None:
    """Remove a colleague or an unused invite, or leave. Access ends at once."""
    org = S.seat_org(db, slug, by, active=False)
    lock_org(db, org.id)
    mine = S.require_seat(db, org.id, by)
    seat = _seat(db, org, seat_id)
    if seat.role == "owner":
        raise BadRequest("transfer ownership first")
    if seat.id != mine.id and not (mine.role == "owner" or (mine.role == "admin" and seat.role == "member")):
        raise Forbidden("you cannot remove this seat")
    if seat.role == "admin" and seat.user_id:
        _cancel_links(db, org.id)
    db.delete(seat)
    db.flush()


def transfer(db: Session, slug: str, by: str, seat_id: str) -> None:
    org = S.seat_org(db, slug, by)
    org = lock_org(db, org.id) or org
    mine = S.require_seat(db, org.id, by)
    if mine.role != "owner":
        raise Forbidden("only the owner can transfer the organisation")
    seat = _seat(db, org, seat_id)
    target = db.get(User, seat.user_id) if seat.accepted else None
    if seat.id == mine.id or target is None or target.status != "active" or not target.adult_confirmed:
        raise BadRequest("choose a teammate who has accepted their seat")
    lock_user(db, target.id)
    owned = db.scalar(select(func.count()).select_from(BusinessSeat).where(
        BusinessSeat.user_id == target.id, BusinessSeat.role == "owner"))
    if owned >= S.MAX_OWNED:
        raise Conflict("that teammate already owns 3 organisations")
    seat.role, mine.role = "owner", "admin"
    db.flush()
    notify(db, target.id, "business.ownership", f"You now own {org.name} on Agora", "", {"org": org.slug})
