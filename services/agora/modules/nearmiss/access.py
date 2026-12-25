"""Who may do what for a team."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import Forbidden, NotFound
from agora.core.models import GroupMember
from agora.core.notify import notify
from agora.modules.moderation import api as moderation

from .models import NMSettings


def require_member(db: Session, group_id: str, user_id: str) -> GroupMember:
    """404 for outsiders: the exchange does not say whether a group exists or takes part."""
    m = groups.membership(db, group_id, user_id)
    if m is None:
        raise NotFound("group not found")
    return m


def require_admin(db: Session, group_id: str, user_id: str) -> None:
    if require_member(db, group_id, user_id).role != "admin":
        raise Forbidden("only a group admin can do this")


def members_may_share(db: Session, group_id: str) -> bool:
    return bool(db.execute(select(NMSettings.members_may_share).where(NMSettings.group_id == group_id)).scalar())


def may_share(db: Session, group_id: str, user_id: str) -> bool:
    m = groups.membership(db, group_id, user_id)
    return m is not None and (m.role == "admin" or members_may_share(db, group_id))


def require_sharer(db: Session, group_id: str, user_id: str) -> None:
    require_member(db, group_id, user_id)
    if not may_share(db, group_id, user_id):
        raise Forbidden("in this group only admins share near-misses")


def set_members_may_share(db: Session, group_id: str, user_id: str, value: bool) -> None:
    require_admin(db, group_id, user_id)
    row = db.execute(select(NMSettings).where(NMSettings.group_id == group_id)).scalar_one_or_none()
    if row is None:
        row = NMSettings(group_id=group_id)
        db.add(row)
    row.members_may_share = value
    db.flush()


def humans(db: Session, group_id: str) -> list[str]:
    return groups.member_ids(db, group_id, humans_only=True)


def admins(db: Session, group_id: str) -> list[str]:
    ids = list(db.execute(select(GroupMember.user_id).where(
        GroupMember.group_id == group_id, GroupMember.left_at.is_(None), GroupMember.role == "admin")).scalars())
    people = set(humans(db, group_id))
    ok = moderation.reachable_ids(db, [i for i in ids if i in people])
    return [i for i in ids if i in ok]


def may_connect(db: Session, user_id: str, group_id: str) -> bool:
    """Is there an admin there this person may reach? Blocks with ordinary members are not looked at: an answer that
    changes when you block someone would say which group they are in."""
    return any(moderation.may_reach(db, user_id, a) for a in admins(db, group_id))


def tell_admins(db: Session, group_id: str, kind: str, title: str, body: str, tab: str, by: str = "") -> None:
    """`by`: the person this comes from; admins they may not reach are not told."""
    data = {"group_id": group_id, "link": f"/near-miss?group={group_id}&tab={tab}"}
    for uid in admins(db, group_id):
        if not by or moderation.may_reach(db, by, uid):
            notify(db, uid, kind, title, body, data)
