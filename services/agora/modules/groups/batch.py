"""What a list of groups needs about each group, in a fixed number of queries: sizes, my role, my state."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.models import GroupMember

from .models import GroupInvite, GroupJoinRequest, GroupMemberRecord


def member_counts(db: Session, group_ids: Iterable[str]) -> dict[str, int]:
    """`len(core.member_ids(db, g))` for every group."""
    ids = set(group_ids)
    counts = dict.fromkeys(ids, 0)
    if ids:
        counts.update(db.execute(select(GroupMember.group_id, func.count()).where(
            GroupMember.group_id.in_(ids), GroupMember.left_at.is_(None)).group_by(GroupMember.group_id)).all())
    return counts


def roles_of(db: Session, group_ids: Iterable[str], user_id: str) -> dict[str, str]:
    """{group: role} of the groups `user_id` is in now."""
    ids = set(group_ids)
    if not ids:
        return {}
    return dict(db.execute(select(GroupMember.group_id, GroupMember.role).where(
        GroupMember.group_id.in_(ids), GroupMember.user_id == user_id, GroupMember.left_at.is_(None))).all())


def states_of(db: Session, group_ids: Iterable[str], user_id: str) -> dict[str, str]:
    """`states.state_of(db, g, user_id)` for every group: banned, member, invited, pending, removed or none."""
    ids = set(group_ids)
    if not ids:
        return {}
    records = dict(db.execute(select(GroupMemberRecord.group_id, GroupMemberRecord.state).where(
        GroupMemberRecord.group_id.in_(ids), GroupMemberRecord.user_id == user_id)).all())
    member = roles_of(db, ids, user_id)
    invited, asked = ({g for g in db.scalars(select(t.group_id).where(
        t.group_id.in_(ids), t.user_id == user_id, t.status == "pending"))} for t in (GroupInvite, GroupJoinRequest))

    def one(g: str) -> str:
        if records.get(g) == "banned":
            return "banned"
        if g in member:
            return "member"
        if g in invited:
            return "invited"
        if g in asked:
            return "pending"
        return "removed" if records.get(g) == "removed" else "none"

    return {g: one(g) for g in ids}
