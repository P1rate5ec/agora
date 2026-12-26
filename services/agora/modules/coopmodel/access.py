"""Who may see and do what in a co-op, and the one lock every change takes.

- Representative: the one person who acts and votes for a member group. Must still belong to that group.
- Admin of a member group: reads everything, appoints the representative, gives notice.
- Other members of a member group: only the summary in `GET /coops/mine`.
- Everyone else, and anyone whose group left: 404, exactly as for a co-op that does not exist."""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import Conflict, Forbidden, NotFound
from agora.core.models import Group, User
from agora.core.notify import notify

from .models import CMCoop, CMMember

MISSING = "co-op not found"


@dataclass(frozen=True)
class Seat:
    member: CMMember
    is_rep: bool
    is_admin: bool


def get_coop(db: Session, coop_id: str) -> CMCoop:
    c = db.get(CMCoop, coop_id)
    if c is None:
        raise NotFound(MISSING)
    return c


def lock_coop(db: Session, coop_id: str) -> CMCoop:
    """Row lock until commit: joins, votes taking effect, checks and exits of one co-op run one after the other. Rows
    read before the lock are read again (`expire_all`), so every rule is checked on the committed state."""
    db.flush()
    c = db.execute(select(CMCoop).where(CMCoop.id == coop_id).with_for_update()
                   .execution_options(populate_existing=True)).scalar_one_or_none()
    if c is None:
        raise NotFound(MISSING)
    if db.get_bind().dialect.name == "postgresql":
        db.expire_all()
    return c


def members(db: Session, coop_id: str, status: str | None = "active") -> list[CMMember]:
    stmt = select(CMMember).where(CMMember.coop_id == coop_id)
    if status:
        stmt = stmt.where(CMMember.status == status)
    return list(db.execute(stmt.order_by(CMMember.created_at, CMMember.id)).scalars())


def seats(db: Session, coop: CMCoop, user_id: str) -> list[Seat]:
    """The user's places in this co-op: member groups they act for or run."""
    out = []
    for m in members(db, coop.id):
        gm = groups.membership(db, m.group_id, user_id)
        if gm is None:
            continue
        rep = m.rep_user_id == user_id and groups.is_member(db, coop.council_group_id, user_id)
        if rep or gm.role == "admin":
            out.append(Seat(m, rep, gm.role == "admin"))
    return out


def require_view(db: Session, coop: CMCoop, user_id: str) -> list[Seat]:
    found = seats(db, coop, user_id)
    if not found:
        raise NotFound(MISSING)
    return found


def require_rep(db: Session, coop: CMCoop, user_id: str) -> CMMember:
    for s in require_view(db, coop, user_id):
        if s.is_rep:
            return s.member
    raise Forbidden("only your group's representative can do this")


def require_seat(db: Session, coop: CMCoop, user_id: str, group_id: str) -> Seat:
    """The user's seat for this one group (representative or admin)."""
    for s in require_view(db, coop, user_id):
        if s.member.group_id == group_id:
            return s
    raise Forbidden("you do not act for this group")


def require_open(coop: CMCoop) -> None:
    if coop.status != "active":
        raise Conflict("this co-op is closed")


def is_archived(db: Session, group_id: str) -> bool:
    g = db.get(Group, group_id)
    return g is None or g.status == "archived"


def group_names(db: Session, ids: set[str]) -> dict[str, str]:
    if not ids:
        return {}
    return {i: n for i, n in db.execute(select(Group.id, Group.name).where(Group.id.in_(ids)))}


def user_names(db: Session, ids: set[str]) -> dict[str, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {i: n for i, n in db.execute(select(User.id, User.display_name).where(User.id.in_(ids), User.status != "deleted"))}


def group_admins(db: Session, group_id: str) -> list[str]:
    from agora.core.models import GroupMember

    return list(db.execute(select(GroupMember.user_id).where(
        GroupMember.group_id == group_id, GroupMember.role == "admin", GroupMember.left_at.is_(None))).scalars())


# The part of the co-op where each alert is dealt with. The people of `_HOME` may not open the co-op.
_TABS = {"check_data": "data", "data_checked": "data", "data_withdrawn": "data", "delete_copies": "data",
         "check_model": "rounds", "result_sent_back": "rounds", "round_cancelled": "rounds", "round_changed": "rounds",
         "model_recorded": "models", "decided": "votes", "not_applied": "votes", "vote_withdrawn": "votes",
         "application": "members", "notice_given": "members", "notice_taken_back": "members", "member_left": "members",
         "seat_empty": "members"}
_HOME = {"invited", "application_declined", "rules_changed", "copies_deleted"}


def tell(db: Session, user_id: str, coop: CMCoop, kind: str, title: str, data: dict | None = None) -> None:
    """One alert, with a link to where it is dealt with. The body is the co-op's name, nothing about people."""
    link = "/co-op-model" if kind in _HOME else f"/co-op-model?coop={coop.id}"
    if kind in _TABS:
        link += f"&tab={_TABS[kind]}"
    notify(db, user_id, f"coopmodel.{kind}", title, coop.name, {"coop_id": coop.id, **(data or {}), "link": link})


def tell_reps(db: Session, coop: CMCoop, kind: str, title: str, data: dict | None = None,
              skip: set[str] | None = None) -> None:
    """Notify every representative except the groups in `skip`."""
    for m in members(db, coop.id):
        if m.rep_user_id and m.group_id not in (skip or set()):
            tell(db, m.rep_user_id, coop, kind, title, data)


def tell_admins(db: Session, group_id: str, coop: CMCoop, kind: str, title: str) -> None:
    for uid in group_admins(db, group_id):
        tell(db, uid, coop, kind, title, {"group_id": group_id})
