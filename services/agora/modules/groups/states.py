"""Membership states and provenance (Kimi M10, third-pass N14).

A person's state towards a group, strongest first: banned > member > invited > pending > removed > none.
`groups_member_records` remembers how each membership started (`via`, `by_user_id`, `link_id`) and how it ended
(left, removed, banned), so removals are not forgotten and the teen rule can tell vetted memberships from
self-service ones (`provenance`).
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import events
from agora.core import groups as core
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group, GroupMember, User

from .models import GroupInvite, GroupJoinRequest, GroupMemberRecord

STATES = ("banned", "member", "invited", "pending", "removed", "none")
VIAS = ("created", "added", "invite", "request", "unknown")


def get_record(db: Session, group_id: str, user_id: str) -> GroupMemberRecord | None:
    return db.execute(select(GroupMemberRecord).where(GroupMemberRecord.group_id == group_id,
                                                      GroupMemberRecord.user_id == user_id)).scalar_one_or_none()


def _upsert(db: Session, group_id: str, user_id: str, **values: Any) -> GroupMemberRecord:
    """One row per (group, user). Two first-time writers race on the unique constraint: the loser re-reads."""
    row = get_record(db, group_id, user_id)
    if row is None:
        row = GroupMemberRecord(group_id=group_id, user_id=user_id, **values)
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
            return row
        except IntegrityError:
            row = get_record(db, group_id, user_id)
            if row is None:
                raise
    for k, v in values.items():
        setattr(row, k, v)
    db.flush()
    return row


def record_join(db: Session, group_id: str, user_id: str, via: str, by_user_id: str | None = None,
                link_id: str | None = None) -> GroupMemberRecord:
    if via not in VIAS:
        raise ValueError(f"unknown provenance {via!r}")
    return _upsert(db, group_id, user_id, state="member", via=via, by_user_id=by_user_id, link_id=link_id,
                   acted_by=None)


def record_exit(db: Session, group_id: str, user_id: str, state: str, acted_by: str | None = None) -> None:
    if state not in ("left", "removed", "banned"):
        raise ValueError(state)
    row = get_record(db, group_id, user_id)
    if row is not None and row.state == "banned" and state != "banned":
        return  # leaving never lifts a ban
    _upsert(db, group_id, user_id, state=state, acted_by=acted_by)


def is_banned(db: Session, group_id: str, user_id: str) -> bool:
    row = get_record(db, group_id, user_id)
    return row is not None and row.state == "banned"


def was_removed(db: Session, group_id: str, user_id: str) -> bool:
    row = get_record(db, group_id, user_id)
    return row is not None and row.state in ("removed", "banned")


def refuse_if_banned(db: Session, group_id: str, user_id: str) -> None:
    if is_banned(db, group_id, user_id):
        raise Forbidden("this person cannot join this group")


def state_of(db: Session, group_id: str, user_id: str) -> str:
    """The viewer's own state towards a group (see module docstring)."""
    if is_banned(db, group_id, user_id):
        return "banned"
    if core.is_member(db, group_id, user_id):
        return "member"
    if db.execute(select(GroupInvite.id).where(GroupInvite.group_id == group_id, GroupInvite.user_id == user_id,
                                               GroupInvite.status == "pending")).first():
        return "invited"
    if db.execute(select(GroupJoinRequest.id).where(GroupJoinRequest.group_id == group_id,
                                                    GroupJoinRequest.user_id == user_id,
                                                    GroupJoinRequest.status == "pending")).first():
        return "pending"
    return "removed" if was_removed(db, group_id, user_id) else "none"


def provenance(db: Session, group_id: str, user_id: str) -> dict[str, Any] | None:
    """How the person's current membership started, or None when they are not a member.
    `vetted` is False for a self-service join through a shareable link (anyone holding the link could use it); the
    creator, people the creator added, direct invites and admin-approved requests are vetted. Memberships made by
    other modules straight through core (interviews, rooms) have no record: via "unknown", vetted False."""
    if not core.is_member(db, group_id, user_id):
        return None
    row = get_record(db, group_id, user_id)
    if row is None or row.state != "member":
        return {"via": "unknown", "by_user_id": None, "link": False, "vetted": False}
    link = row.link_id is not None
    vetted = row.via in ("created", "added", "request") or (row.via == "invite" and not link)
    return {"via": row.via, "by_user_id": row.by_user_id, "link": link, "vetted": vetted}


def my_states(db: Session, user_id: str) -> list[dict[str, Any]]:
    """Every group the person has a state with (member, invited, pending, removed, banned), with its name.
    Archived groups are left out."""
    ids: set[str] = {g.id for g in core.groups_of(db, user_id)}
    ids |= set(db.execute(select(GroupInvite.group_id).where(GroupInvite.user_id == user_id,
                                                             GroupInvite.status == "pending")).scalars())
    ids |= set(db.execute(select(GroupJoinRequest.group_id).where(GroupJoinRequest.user_id == user_id,
                                                                  GroupJoinRequest.status == "pending")).scalars())
    ids |= set(db.execute(select(GroupMemberRecord.group_id).where(
        GroupMemberRecord.user_id == user_id, GroupMemberRecord.state.in_(("removed", "banned")))).scalars())
    if not ids:
        return []
    groups = db.execute(select(Group).where(Group.id.in_(ids), Group.status != "archived")).scalars().all()
    out = [{"group_id": g.id, "group_name": g.name, "state": state_of(db, g.id, user_id)} for g in groups]
    order = {s: i for i, s in enumerate(STATES)}
    return sorted(out, key=lambda r: (order[r["state"]], r["group_name"].lower()))


# ---------------------------------------------------------------- bans (admins only; routes check the role)
def ban(db: Session, group: Group, admin_id: str, user_id: str) -> GroupMemberRecord:
    from .service import _lock_group, _require_admin_now

    if user_id == admin_id:
        raise BadRequest("you cannot ban yourself")
    if db.get(User, user_id) is None:
        raise NotFound("user not found")
    _lock_group(db, group.id)
    _require_admin_now(db, group.id, admin_id)
    m = core.membership(db, group.id, user_id)
    if m is not None and m.role == "admin":
        raise Conflict("make this admin a member first, then ban them")
    if m is not None:
        core.remove_member(db, group.id, user_id)
    now = utcnow()
    for inv in db.execute(select(GroupInvite).where(GroupInvite.group_id == group.id, GroupInvite.user_id == user_id,
                                                    GroupInvite.status == "pending")).scalars():
        inv.status, inv.decided_at = "revoked", now
    for req in db.execute(select(GroupJoinRequest).where(GroupJoinRequest.group_id == group.id,
                                                         GroupJoinRequest.user_id == user_id,
                                                         GroupJoinRequest.status == "pending")).scalars():
        req.status, req.decided_by = "declined", admin_id
    row = _upsert(db, group.id, user_id, state="banned", acted_by=admin_id)
    events.publish(db, "group.member_banned", {"group_id": group.id, "user_id": user_id})
    return row


def unban(db: Session, group_id: str, user_id: str) -> GroupMemberRecord:
    row = get_record(db, group_id, user_id)
    if row is None or row.state != "banned":
        raise NotFound("not banned")
    row.state = "removed"  # still remembered as removed: only an admin can invite them back
    db.flush()
    events.publish(db, "group.member_unbanned", {"group_id": group_id, "user_id": user_id})
    return row


def list_bans(db: Session, group_id: str) -> list[dict[str, Any]]:
    rows = db.execute(select(GroupMemberRecord, User).join(User, User.id == GroupMemberRecord.user_id).where(
        GroupMemberRecord.group_id == group_id, GroupMemberRecord.state == "banned")
        .order_by(GroupMemberRecord.updated_at.desc())).all()
    return [{"user_id": u.id, "display_name": u.display_name, "banned_by": r.acted_by,
             "banned_at": r.updated_at.isoformat() if r.updated_at else None} for r, u in rows]


def blocked_with_a_member(db: Session, group_id: str, user_id: str) -> bool:
    """True when the person blocked, or is blocked by, any current member (fails closed: see service.is_blocked)."""
    from .service import is_blocked

    ids = db.execute(select(GroupMember.user_id).where(GroupMember.group_id == group_id,
                                                       GroupMember.left_at.is_(None))).scalars().all()
    return any(is_blocked(db, user_id, other) for other in ids if other != user_id)


# ---------------------------------------------------------------- account deletion and export
def erase_user(db: Session, user_id: str) -> None:
    """Account deletion: drop the person's own rows in this module's tables and forget them as inviter or actor.
    (Their membership rows are handled by core.groups.erase_user.)"""
    from sqlalchemy import delete
    from sqlalchemy import update as sa_update

    from .models import GroupInviteLink

    db.execute(delete(GroupMemberRecord).where(GroupMemberRecord.user_id == user_id))
    db.execute(sa_update(GroupMemberRecord).where(GroupMemberRecord.by_user_id == user_id).values(by_user_id=None))
    db.execute(sa_update(GroupMemberRecord).where(GroupMemberRecord.acted_by == user_id).values(acted_by=None))
    db.execute(delete(GroupInvite).where(GroupInvite.user_id == user_id))
    db.execute(sa_update(GroupInvite).where(GroupInvite.invited_by == user_id).values(invited_by=""))
    db.execute(delete(GroupJoinRequest).where(GroupJoinRequest.user_id == user_id))
    db.execute(sa_update(GroupJoinRequest).where(GroupJoinRequest.decided_by == user_id).values(decided_by=None))
    # their links stop working at once and no longer name them
    db.execute(sa_update(GroupInviteLink).where(GroupInviteLink.created_by == user_id, GroupInviteLink.revoked_at.is_(None))
               .values(revoked_at=utcnow()))
    db.execute(sa_update(GroupInviteLink).where(GroupInviteLink.created_by == user_id).values(created_by=""))
    db.execute(sa_update(GroupInviteLink).where(GroupInviteLink.revoked_by == user_id).values(revoked_by=None))
    db.flush()


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """The person's own group states and how they joined (no other members' data)."""
    rows = db.execute(select(GroupMemberRecord).where(GroupMemberRecord.user_id == user_id)).scalars().all()
    return {"memberships": my_states(db, user_id),
            "records": [{"group_id": r.group_id, "state": r.state, "via": r.via,
                         "joined_by_link": r.link_id is not None} for r in rows]}
