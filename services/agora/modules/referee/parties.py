"""Who may act and look for each party of a referee check, how a party is named, and who may be asked at all."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import membership
from agora.core.models import Group, GroupMember, User

from .models import RefereeSession

DELETED = "deleted"


def check_party(db: Session, kind: str, pid: str) -> None:
    if kind == "user":
        u = db.get(User, pid)
        if u is None or u.status in ("banned", "deleted"):
            raise NotFound("party not found")
    elif kind == "group":
        if db.get(Group, pid) is None:
            raise NotFound("party not found")
    else:
        raise BadRequest("party kind must be user or group")


def actors(db: Session, kind: str, pid: str) -> list[str]:
    """Humans who may act for a party: the user, or the group's active human admins."""
    if kind == "user":
        return [pid]
    return list(db.execute(select(GroupMember.user_id).join(User, User.id == GroupMember.user_id).where(
        GroupMember.group_id == pid, GroupMember.left_at.is_(None), GroupMember.role == "admin",
        User.is_agent.is_(False), User.status == "active").order_by(GroupMember.user_id)).scalars())


def can_view(db: Session, kind: str, pid: str, user_id: str) -> bool:
    return user_id == pid if kind == "user" else membership(db, pid, user_id) is not None


def viewing_side(db: Session, s: RefereeSession, user_id: str) -> str | None:
    if can_view(db, s.a_kind, s.a_id, user_id):
        return "a"
    if can_view(db, s.b_kind, s.b_id, user_id):
        return "b"
    return None


def acting_side(db: Session, s: RefereeSession, user_id: str) -> str:
    for side, kind, pid in (("a", s.a_kind, s.a_id), ("b", s.b_kind, s.b_id)):
        if user_id in actors(db, kind, pid):
            return side
    if viewing_side(db, s, user_id):
        raise Forbidden("only the user or a group admin can act for a party")
    raise NotFound("this check was not found")


def reachable_actors(db: Session, proposer_id: str, kind: str, pid: str) -> list[str]:
    """The people of the invited party that `proposer_id` may contact. A person who cannot be contacted (blocked either
    way, deactivated, an AI agent, unknown) is simply "not found". A group is refused only when none of its admins can
    be contacted, with one answer for every cause, so the refusal never tells anyone that somebody blocked them."""
    from agora.modules.moderation import api as mod_api

    if kind == "user":
        u = db.get(User, pid)
        if u is None or u.is_agent or not mod_api.may_reach(db, proposer_id, pid):
            raise NotFound("party not found")
        return [pid]
    g = db.get(Group, pid)
    if g is None or g.status != "open":
        raise NotFound("party not found")
    people = [u for u in actors(db, kind, pid) if u != proposer_id and mod_api.may_reach(db, proposer_id, u)]
    if not people:
        raise Conflict("this group cannot take part right now")
    return people


def still_in_touch(db: Session, s: RefereeSession) -> bool:
    """For two people: may they still be in contact? (Groups keep going: other admins can act.)"""
    if s.a_kind != "user" or s.b_kind != "user":
        return True
    from agora.modules.moderation import api as mod_api

    return bool(mod_api.may_reach(db, s.a_id, s.b_id))


def _is_public(g: Group) -> bool:
    meta = g.meta or {}
    if meta.get("visibility") in ("private", "public"):
        return meta["visibility"] == "public"
    return meta.get("discoverable") is True or meta.get("listed") is True


class Names:
    """Party names for a batch of sessions (two queries). A private group's name is shown to the other party only once
    that group has approved something, so knowing a group's id is never a way to learn its name."""

    def __init__(self, db: Session, sessions: Iterable[RefereeSession]) -> None:
        users, groups = set(), set()
        for s in sessions:
            for kind, pid in ((s.a_kind, s.a_id), (s.b_kind, s.b_id)):
                (users if kind == "user" else groups).add(pid)
        self.users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(users)))} if users else {}
        self.groups = {g.id: g for g in db.scalars(select(Group).where(Group.id.in_(groups)))} if groups else {}

    def party(self, s: RefereeSession, side: str, viewer_side: str | None) -> dict:
        kind, pid = (s.a_kind, s.a_id) if side == "a" else (s.b_kind, s.b_id)
        name: str | None = None
        if kind == "user":
            u = self.users.get(pid)
            name = u.display_name if u is not None and u.status != DELETED else "Deleted member"
        else:
            g = self.groups.get(pid)
            if g is not None and (viewer_side == side or side in (s.approvals or {}) or _is_public(g)):
                name = g.name
        return {"kind": kind, "id": pid, "name": name}
