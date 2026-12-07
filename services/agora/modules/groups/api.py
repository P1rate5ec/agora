"""Functions other modules may call."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core import groups as core

from . import membership, service


def group_info(db: Session, group_id: str, viewer_id: str | None = None) -> dict[str, Any]:
    return service.describe(db, core.get_group(db, group_id), viewer_id)


def members_with_names(db: Session, group_id: str) -> list[dict[str, Any]]:
    return service.list_members(db, group_id)


def max_members(db: Session, group_id: str) -> int:
    return service.max_members(core.get_group(db, group_id))


def membership_origin(db: Session, group_id: str, user_id: str) -> dict[str, Any] | None:
    """How the user's CURRENT membership began: {via, by_user_id, chosen, joined_at} or None (unknown: treat as not
    chosen). via: created | invite | join_request | direct | system. Used by the rule for younger members (N2)."""
    row = membership.origin(db, group_id, user_id)
    m = core.membership(db, group_id, user_id)
    if row is None or m is None:
        return None
    return {"via": row.via, "by_user_id": row.by_user_id, "chosen": bool(row.chosen), "joined_at": m.joined_at}


def offer_invite(db: Session, group_id: str, user_id: str, invited_by: str) -> str:
    """Create (or return) a pending invite the person must accept, without the connection rule. For system paths that
    must not add people directly (AI rooms, interviews). Returns the invite id."""
    return membership.offer_invite(db, core.get_group(db, group_id), user_id, invited_by).id


def record_origin(db: Session, group_id: str, user_id: str, via: str, by_user_id: str | None, chosen: bool) -> None:
    """Record how a membership began (see membership_origin) when another module adds a member."""
    membership.record_origin(db, group_id, user_id, via, by_user_id, chosen)


def is_removed(db: Session, group_id: str, user_id: str) -> bool:
    """True if a group admin removed the user and no admin has let them back in (N14)."""
    return membership.is_removed(db, group_id, user_id)


def blocked_by_a_member(db: Session, group_id: str, user_id: str) -> bool:
    """True if a current member of the group blocked the user (N14)."""
    return membership.blocked_by_a_member(db, group_id, user_id)


def has_pending_join_request(db: Session, group_id: str, user_id: str) -> bool:
    """True if the user asked to join the group and no admin has decided yet."""
    from sqlalchemy import select

    from .models import GroupJoinRequest

    return db.execute(select(GroupJoinRequest.id).where(
        GroupJoinRequest.group_id == group_id, GroupJoinRequest.user_id == user_id,
        GroupJoinRequest.status == "pending").limit(1)).first() is not None
