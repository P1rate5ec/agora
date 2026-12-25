"""Small secure groups. Being in one lets members write to each other in that conversation only, so nobody is put in
one: each person accepts first, and a declined invitation is never sent again. The title is not known to the server."""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.notify import notify

from . import devices, policy
from .models import DECLINED, INVITED, JOINED, SecuremsgGroup, SecuremsgGroupMember
from .policy import Rejected

MAX_GROUPS = 200  # joined or invited, per member


def _members(db: Session, conv: str) -> dict[str, SecuremsgGroupMember]:
    rows = db.scalars(select(SecuremsgGroupMember).where(SecuremsgGroupMember.conv_id == conv).order_by(
        SecuremsgGroupMember.changed_at, SecuremsgGroupMember.id))
    return {m.user_id: m for m in rows}


def _open(db: Session, conv: str, user_id: str) -> tuple[SecuremsgGroup, dict[str, SecuremsgGroupMember]]:
    """The group, locked for a change. Someone who is not in it gets the same answer as for no group."""
    policy.lock(db, f"group:{conv}")
    group = db.get(SecuremsgGroup, conv, populate_existing=True)
    members = _members(db, conv)
    if group is None or user_id not in members:
        raise LookupError("group not found")
    return group, members


def _touch(db: Session, group: SecuremsgGroup) -> None:
    group.version += 1
    db.flush()


def _may_invite(db: Session, inviter: str, user_id: str) -> None:
    from agora.core.models import User

    user = db.get(User, user_id)
    if user is None or user.is_agent or not policy.may_contact(db, inviter, user_id):
        raise Rejected("not_allowed", "You can only invite people you are connected with or share a group with.")


def _open_count(db: Session, user_id: str) -> int:
    return db.scalar(select(func.count()).select_from(SecuremsgGroupMember).where(
        SecuremsgGroupMember.user_id == user_id, SecuremsgGroupMember.state != DECLINED)) or 0


def _invite(db: Session, conv: str, inviter: str, user_id: str) -> None:
    if _open_count(db, user_id) >= MAX_GROUPS:
        raise Rejected("group_full", "This person cannot take more invitations right now.")
    db.add(SecuremsgGroupMember(conv_id=conv, user_id=user_id, state=INVITED, invited_by=inviter))
    mod = policy.moderation()
    if mod is None or inviter not in mod.muted_ids(db, user_id):
        notify(db, user_id, "securemsg.group_invite", "You have an invitation to a secure group", "", {})


def create(db: Session, owner: str, user_ids: list[str]) -> dict[str, Any]:
    others = [u for u in dict.fromkeys(user_ids) if u != owner]
    if not others:
        raise Rejected("bad_message", "Choose at least one person.")
    if len(others) + 1 > policy.MAX_GROUP_MEMBERS:
        raise Rejected("group_full", f"A secure group has at most {policy.MAX_GROUP_MEMBERS} people, you included.")
    policy.limit(db, owner, "group", 20, 86400)
    if _open_count(db, owner) >= MAX_GROUPS:
        raise Rejected("group_full", "You are in too many secure groups. Leave one first.")
    for uid in others:
        _may_invite(db, owner, uid)
    conv = policy.new_conv_id()
    db.add(SecuremsgGroup(conv_id=conv, owner_user_id=owner, version=1))
    db.add(SecuremsgGroupMember(conv_id=conv, user_id=owner, state=JOINED))
    for uid in others:
        _invite(db, conv, owner, uid)
    db.flush()
    return view(db, conv, owner)


def invite(db: Session, conv: str, owner: str, user_id: str) -> dict[str, Any]:
    group, members = _open(db, conv, owner)
    _owner_only(group, owner)
    now_in = members.get(user_id)
    if now_in is not None and now_in.state != DECLINED:
        return view(db, conv, owner)
    if now_in is not None:  # they said no: they can still accept that invitation, but are not asked again
        raise Rejected("not_allowed", "This person declined. They can still accept the first invitation themselves.")
    if sum(m.state != DECLINED for m in members.values()) >= policy.MAX_GROUP_MEMBERS:
        raise Rejected("group_full", f"A secure group has at most {policy.MAX_GROUP_MEMBERS} people.")
    policy.limit(db, owner, "invite", 50, 86400)
    _may_invite(db, owner, user_id)
    _invite(db, conv, owner, user_id)
    _touch(db, group)
    return view(db, conv, owner)


def _owner_only(group: SecuremsgGroup, user_id: str) -> None:
    if group.owner_user_id != user_id:
        raise Rejected("not_allowed", "Only the person who runs this group can do that.", 403)


def accept(db: Session, conv: str, user_id: str) -> dict[str, Any]:
    group, members = _open(db, conv, user_id)
    me = members[user_id]
    if me.state == JOINED:
        return view(db, conv, user_id)
    if not policy.reachable(db, user_id, group.owner_user_id):
        raise Rejected("not_allowed", "This invitation is no longer open.")
    if me.state == DECLINED and sum(m.state != DECLINED for m in members.values()) >= policy.MAX_GROUP_MEMBERS:
        raise Rejected("group_full", "This group is full now.")
    me.state, me.changed_at = JOINED, utcnow()
    _touch(db, group)
    return view(db, conv, user_id)


def decline(db: Session, conv: str, user_id: str) -> dict[str, Any]:
    group, members = _open(db, conv, user_id)
    if members[user_id].state == JOINED:
        raise Rejected("not_allowed", "You are in this group. Leave it instead.")
    if members[user_id].state == INVITED:
        members[user_id].state, members[user_id].changed_at = DECLINED, utcnow()
        _touch(db, group)
    return view(db, conv, user_id)


def leave(db: Session, conv: str, user_id: str) -> None:
    group, members = _open(db, conv, user_id)
    if members[user_id].state != JOINED:
        raise Rejected("not_in_group", "You are not in this group.")
    _drop_member(db, group, members, user_id)


def remove(db: Session, conv: str, owner: str, user_id: str) -> dict[str, Any]:
    group, members = _open(db, conv, owner)
    _owner_only(group, owner)
    if user_id == owner:
        raise Rejected("not_allowed", "To go yourself, leave the group.")
    if user_id in members and members[user_id].state != DECLINED:
        _drop_member(db, group, members, user_id)
    return view(db, conv, owner)


def _drop_member(db: Session, group: SecuremsgGroup, members: dict[str, SecuremsgGroupMember], user_id: str) -> None:
    """Take someone out. The longest-standing member takes over from an owner; a group nobody is in goes."""
    db.delete(members.pop(user_id))
    joined = [m for m in members.values() if m.state == JOINED]
    if not joined:
        for m in members.values():
            db.delete(m)
        db.delete(group)
        db.flush()
        return
    if group.owner_user_id == user_id:
        group.owner_user_id = joined[0].user_id
    _touch(db, group)


# ---------------------------------------------------------------- views
def view(db: Session, conv: str, user_id: str) -> dict[str, Any]:
    group, members = db.get(SecuremsgGroup, conv), _members(db, conv)
    if group is None or user_id not in members:
        raise LookupError("group not found")
    me = members[user_id]
    names = policy.names(db, [*members, *([me.invited_by] if me.invited_by else [])])
    people = [{"user_id": uid, "display_name": names.get(uid, "Agora member"), "state": m.state,
               "reachable": policy.reachable(db, user_id, uid)} for uid, m in members.items() if m.state != DECLINED]
    by = me.invited_by
    return {"conv": conv, "version": group.version, "my_state": me.state, "owner_user_id": group.owner_user_id,
            "invited_by": {"user_id": by, "display_name": names.get(by, "Agora member")} if by else None,
            "created_at": devices._iso(group.created_at), "members": people}


def mine(db: Session, user_id: str) -> list[dict[str, Any]]:
    convs = db.scalars(select(SecuremsgGroupMember.conv_id).where(SecuremsgGroupMember.user_id == user_id).order_by(
        SecuremsgGroupMember.changed_at.desc()).limit(MAX_GROUPS)).all()
    out = [view(db, c, user_id) for c in convs]
    # An invitation from someone the member has since blocked, or whose account is gone, is not shown.
    return [g for g in out if g["my_state"] == JOINED or policy.reachable(db, user_id, g["owner_user_id"])]


# ---------------------------------------------------------------- lifecycle
def erase_user(db: Session, user_id: str) -> None:
    rows = db.scalars(select(SecuremsgGroupMember).where(SecuremsgGroupMember.user_id == user_id)).all()
    for conv in sorted({r.conv_id for r in rows}):
        try:
            group, members = _open(db, conv, user_id)
        except LookupError:
            continue
        _drop_member(db, group, members, user_id)
    for m in db.scalars(select(SecuremsgGroupMember).where(SecuremsgGroupMember.invited_by == user_id)):
        m.invited_by = None
    db.flush()
