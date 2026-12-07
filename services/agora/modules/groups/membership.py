"""How memberships begin and end (third-pass audit N2 and N14).

- Origins: every join through this module records how it happened (`GroupMemberOrigin`). The rule for younger members
  (moderation `teen_pair_allowed`) counts a shared group only when the younger member chose to be there.
- Removals: an admin removal is remembered (`GroupRemoval`); only a group admin can bring the person back.
- Blocks inside groups: someone a current member blocked cannot be invited or admitted; members who blocked each other
  do not see each other in the member list (the chat engine already mutes the blocked person for the blocker).
- Younger members are never added to a group by someone else: they get an invite and join only if they accept.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core import groups as core
from agora.core.ids import utcnow
from agora.core.models import Group, User
from agora.core.notify import notify

from .models import GroupInvite, GroupMemberOrigin, GroupRemoval

VIA = ("created", "invite", "join_request", "direct", "system")


def _mod():
    try:
        from agora.modules.moderation import api
    except ImportError as exc:  # fail closed (audit M13)
        raise HTTPException(status_code=503, detail="safety checks are unavailable; try again later") from exc
    return api


def is_minor(db: Session, user_id: str) -> bool:
    return bool(_mod().is_minor(db, user_id))


# ---------------------------------------------------------------- origins
def record_origin(db: Session, group_id: str, user_id: str, via: str, by_user_id: str | None, chosen: bool) -> None:
    if via not in VIA:
        raise ValueError(f"unknown via {via}")
    db.add(GroupMemberOrigin(group_id=group_id, user_id=user_id, via=via, by_user_id=by_user_id, chosen=chosen))
    db.flush()


def origin(db: Session, group_id: str, user_id: str) -> GroupMemberOrigin | None:
    """The origin of the CURRENT membership: the latest origin row recorded at or after the active join."""
    m = core.membership(db, group_id, user_id)
    if m is None:
        return None
    row = db.execute(select(GroupMemberOrigin).where(
        GroupMemberOrigin.group_id == group_id, GroupMemberOrigin.user_id == user_id)
        .order_by(GroupMemberOrigin.created_at.desc()).limit(1)).scalar_one_or_none()
    if row is None:
        return None
    joined, made = _aware(m.joined_at), _aware(row.created_at)
    if joined is not None and made is not None and (joined - made).total_seconds() > 5:
        return None  # the row belongs to an earlier membership (left and came back another way)
    return row


def _aware(dt):
    from datetime import UTC

    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


# ---------------------------------------------------------------- removals
def is_removed(db: Session, group_id: str, user_id: str) -> bool:
    return db.execute(select(GroupRemoval.id).where(GroupRemoval.group_id == group_id, GroupRemoval.user_id == user_id,
                                                    GroupRemoval.lifted_at.is_(None)).limit(1)).first() is not None


def record_removal(db: Session, group_id: str, user_id: str, removed_by: str) -> None:
    if not is_removed(db, group_id, user_id):
        db.add(GroupRemoval(group_id=group_id, user_id=user_id, removed_by=removed_by))
        db.flush()


def lift_removal(db: Session, group_id: str, user_id: str, admin_id: str) -> None:
    for row in db.execute(select(GroupRemoval).where(GroupRemoval.group_id == group_id, GroupRemoval.user_id == user_id,
                                                     GroupRemoval.lifted_at.is_(None))).scalars():
        row.lifted_at, row.lifted_by = utcnow(), admin_id
    db.flush()


# ---------------------------------------------------------------- blocks inside a group
def blocked_by_a_member(db: Session, group_id: str, user_id: str) -> bool:
    """True if a current member blocked `user_id` (a block made by `user_id` does not keep them out)."""
    blockers = _mod().blocked_by(db, user_id)
    return bool(blockers) and any(m in blockers for m in core.member_ids(db, group_id))


def hidden_for(db: Session, viewer_id: str) -> set[str]:
    """Members the viewer does not see in member lists: anyone blocked by, or blocking, the viewer."""
    return set(_mod().blocked_ids(db, viewer_id))


# ---------------------------------------------------------------- invites without a connection (system paths)
def offer_invite(db: Session, group: Group, user_id: str, invited_by: str) -> GroupInvite:
    """A pending invite that the person (or an agent's owner) must accept. Used where the person must consent instead
    of being added: younger members named at group creation, AI room owners, interview newcomers."""
    existing = db.execute(select(GroupInvite).where(GroupInvite.group_id == group.id, GroupInvite.user_id == user_id,
                                                    GroupInvite.status == "pending")).scalar_one_or_none()
    if existing:
        return existing
    inv = GroupInvite(group_id=group.id, user_id=user_id, invited_by=invited_by)
    db.add(inv)
    db.flush()
    u = db.get(User, user_id)
    to = u.owner_user_id if u is not None and u.is_agent and u.owner_user_id else user_id
    notify(db, to, "group_invite", "You have a group invitation", "", {"invite_id": inv.id, "group_id": group.id})
    events.publish(db, "group.invited", {"group_id": group.id, "user_id": user_id, "invited_by": invited_by})
    return inv
