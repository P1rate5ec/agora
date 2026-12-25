"""The two groups of a proposal: who acts for them, who may be contacted, what each is called."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import Conflict, Forbidden, NotFound
from agora.core.models import Group, GroupMember, User
from agora.core.notify import notify

from .models import ScoreProposal

SIDES = ("model", "data")


def group_of(p: ScoreProposal, side: str) -> str:
    return p.model_group_id if side == "model" else p.data_group_id


def side_of(p: ScoreProposal, group_id: str) -> str:
    return "model" if group_id == p.model_group_id else "data"


def admins(db: Session, group_id: str) -> list[str]:
    return list(db.execute(select(GroupMember.user_id).join(User, User.id == GroupMember.user_id).where(
        GroupMember.group_id == group_id, GroupMember.left_at.is_(None), GroupMember.role == "admin",
        User.is_agent.is_(False), User.status == "active").order_by(GroupMember.user_id)).scalars())


def open_group(db: Session, group_id: str) -> Group:
    g = db.get(Group, group_id)
    if g is None:
        raise NotFound("group not found")
    if g.status != "open":
        raise Conflict("this group is archived")
    return g


def reachable_admins(db: Session, user_id: str, group_id: str) -> list[str]:
    """The invited group's admins this person may contact. One answer for every reason why nobody can be, so it
    never tells anyone that somebody blocked them."""
    from agora.modules.moderation import api as mod_api

    people = [u for u in admins(db, group_id) if u != user_id and mod_api.may_reach(db, user_id, u)]
    if not people:
        raise Conflict("this group cannot take part right now")
    return people


def admin_side(db: Session, p: ScoreProposal, user_id: str) -> str:
    """The group id this person acts for. Somebody who runs both groups cannot act: two sides means two people."""
    mine = [g for g in (p.model_group_id, p.data_group_id) if user_id in admins(db, g)]
    if not mine:
        raise Forbidden("group admins of either party only")
    if len(mine) == 2:
        raise Forbidden("you run both groups, so another admin has to act for one of them")
    return mine[0]


def tell(db: Session, p: ScoreProposal, kind: str, title: str, sides: Iterable[str] = SIDES,
         skip: Iterable[str | None] = ()) -> None:
    for side in sides:
        for u in admins(db, group_of(p, side)):
            if u not in skip:
                notify(db, u, kind, title, "", {"proposal_id": p.id})


def _is_public(g: Group) -> bool:
    meta = g.meta or {}
    if meta.get("visibility") in ("private", "public"):
        return meta["visibility"] == "public"
    return meta.get("discoverable") is True or meta.get("listed") is True


class Names:
    """Group names for a batch of proposals. A private group's name reaches the other side only after it approved."""

    def __init__(self, db: Session, rows: Iterable[ScoreProposal]) -> None:
        ids = {g for p in rows for g in (p.model_group_id, p.data_group_id)}
        self.groups = {g.id: g for g in db.scalars(select(Group).where(Group.id.in_(ids)))} if ids else {}

    def name(self, p: ScoreProposal, side: str, viewer_side: str | None) -> str | None:
        gid = group_of(p, side)
        g = self.groups.get(gid)
        if g is None or not (side == viewer_side or gid in (p.approvals or {}) or _is_public(g)):
            return None
        return g.name
