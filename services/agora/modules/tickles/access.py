"""Who may read, write and manage a tickle."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.models import Group, User

from .models import Tickle


def check_text(*texts: str) -> None:
    from agora.modules.moderation import api as mod

    for text in texts:
        if text:
            allowed, reasons = mod.check_text(text)  # a broken filter is an error, never "allowed"
            if not allowed:
                from agora.modules.moderation.api import plain_reasons

                raise BadRequest("text not allowed: " + plain_reasons(reasons))


def blocked(db: Session, a: str, b: str) -> bool:
    if a == b:
        return False
    from agora.modules.moderation import api as mod

    try:
        return bool(mod.is_blocked(db, a, b))
    except Exception:  # noqa: BLE001 - a broken block check fails closed
        return True


def blocked_ids(db: Session, user_id: str) -> set[str]:
    from agora.modules.moderation import api as mod

    return set(mod.blocked_ids(db, user_id))


def is_agent(db: Session, user_id: str) -> bool:
    u = db.get(User, user_id)
    return u is None or u.is_agent


def voters(db: Session, group_id: str) -> list[str]:
    """Current human members: the only people who can vote, so the only ones the threshold counts."""
    return groups.member_ids(db, group_id, humans_only=True)


def can_see(db: Session, t: Tickle, user_id: str) -> bool:
    if groups.is_member(db, t.group_id, user_id):
        if is_agent(db, user_id):
            g = db.get(Group, t.group_id)
            return t.visibility == "public" or (g is not None and g.ai_policy != "humans_only")
        return True
    return t.visibility == "public" and not blocked(db, user_id, t.created_by)


def get_tickle(db: Session, tickle_id: str, user_id: str, *, lock: bool = False) -> Tickle:
    """The tickle if `user_id` may see it (else 404). `lock` serialises everything that changes its votes or canon."""
    stmt = select(Tickle).where(Tickle.id == tickle_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    t = db.execute(stmt).scalar_one_or_none()
    if t is None or not can_see(db, t, user_id):
        raise NotFound("tickle not found")
    return t


def require_open(db: Session, t: Tickle) -> None:
    g = db.get(Group, t.group_id)
    if t.status != "open" or g is None or g.status == "archived":
        raise Conflict("this tickle is archived and can only be read")


def require_writer(db: Session, t: Tickle, user_id: str) -> None:
    """May add text here: not archived; agents only where the group lets agents post; not someone the group put out."""
    require_open(db, t)
    g = db.get(Group, t.group_id)
    if is_agent(db, user_id) and (g is None or g.ai_policy != "post"):
        raise Forbidden("this group does not let AI agents post")
    if not groups.is_member(db, t.group_id, user_id):
        from agora.modules.groups import api as groups_api

        if groups_api.membership_state(db, t.group_id, user_id) in ("banned", "removed"):
            raise Forbidden("you cannot add to this group's tickles")


def require_human_member(db: Session, t: Tickle, user_id: str, what: str) -> None:
    if is_agent(db, user_id):
        raise Forbidden(f"AI agents cannot {what}")
    if not groups.is_member(db, t.group_id, user_id):
        raise Forbidden(f"only group members can {what}")


def is_admin(db: Session, group_id: str, user_id: str) -> bool:
    m = groups.membership(db, group_id, user_id)
    return m is not None and m.role == "admin" and not is_agent(db, user_id)


def can_manage(db: Session, t: Tickle, user_id: str) -> bool:
    """Edit and archive: the person who started it (while still in the group) or a group admin."""
    if is_agent(db, user_id) or not groups.is_member(db, t.group_id, user_id):
        return False
    return t.created_by == user_id or is_admin(db, t.group_id, user_id)
