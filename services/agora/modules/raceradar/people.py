"""Who in a group Race Radar may tell, and whether two groups may be put in touch."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.errors import Forbidden, NotFound
from agora.core.models import Group, GroupMember
from agora.core.notify import notify
from agora.modules.moderation import api as moderation


def require_member(db: Session, group_id: str, user_id: str) -> GroupMember:
    """404 for people outside the group: Race Radar does not say whether a group exists or uses it."""
    m = core_groups.membership(db, group_id, user_id)
    if m is None:
        raise NotFound("group not found")
    return m


def require_admin(db: Session, group_id: str, user_id: str) -> None:
    if require_member(db, group_id, user_id).role != "admin":
        raise Forbidden("only a group admin can do this")


def humans(db: Session, group_id: str) -> list[str]:
    return core_groups.member_ids(db, group_id, humans_only=True)


def admins(db: Session, group_id: str) -> list[str]:
    """Reachable human admins (not banned, deactivated or deleted)."""
    ids = list(db.execute(select(GroupMember.user_id).where(
        GroupMember.group_id == group_id, GroupMember.left_at.is_(None), GroupMember.role == "admin")).scalars())
    people = set(humans(db, group_id))
    ok = moderation.reachable_ids(db, [i for i in ids if i in people])
    return [i for i in ids if i in ok]


def watching(db: Session, group_id: str) -> bool:
    """Is this group still one Race Radar works for: open, and someone there to tell?"""
    g = db.get(Group, group_id)
    return g is not None and g.status == "open" and bool(admins(db, group_id))


def may_meet(db: Session, group_a: str, group_b: str) -> bool:
    """The contact rule for two groups: no shared member (nobody can probe their own side), no block between anyone on
    the two sides, and at least one pair of admins who may reach each other."""
    a, b = set(humans(db, group_a)), set(humans(db, group_b))
    if a & b or any(moderation.blocked_ids(db, u) & b for u in a):
        return False
    return any(moderation.may_reach(db, x, y) for x in admins(db, group_a) for y in admins(db, group_b))


def tell(db: Session, group_id: str, kind: str, title: str, body: str, tab: str) -> None:
    data = {"group_id": group_id, "link": f"/race-radar?group={group_id}&tab={tab}"}
    for uid in moderation.reachable_ids(db, humans(db, group_id)):
        notify(db, uid, kind, title, body, data)
