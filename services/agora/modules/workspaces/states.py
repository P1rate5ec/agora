"""The state machine, the audit trail and who gets told. Everything else in this module builds on these helpers.

requested -> awaiting_funds -> provisioning -> active -> low_balance -> grace -> paused -> (resumed) active
any live rented state -> ending -> ended (wipe, only after explicit confirmation; `ending` lasts until the provider
says the server and every snapshot are gone). own_server: enrolling -> active -> unreachable -> detached.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import Conflict
from agora.core.models import Group, GroupMember, User
from agora.core.notify import notify

from .models import Workspace, WorkspaceEvent

PERIOD = timedelta(days=30)
TRANSITIONS: dict[str, set[str]] = {
    "requested": {"awaiting_funds", "provisioning", "ending"},
    "awaiting_funds": {"provisioning", "ending"},
    "provisioning": {"active", "failed", "ending"},
    "active": {"low_balance", "grace", "failed", "ending", "unreachable", "detached"},
    "low_balance": {"active", "grace", "failed", "ending"},
    "grace": {"active", "paused", "failed", "ending"},
    "paused": {"active", "failed", "ending"},
    "failed": {"awaiting_funds", "ending"},
    "ending": {"ended"},
    "ended": set(),
    # provider `own_server` (ownserver.py)
    "enrolling": {"active", "detached"},
    "unreachable": {"active", "detached"},
    "detached": set(),
}
FINISHED_STATES = ("ended", "detached")
LIVE_STATES = tuple(s for s in TRANSITIONS if s not in FINISHED_STATES)
UP_STATES = ("active", "low_balance", "grace", "unreachable")  # members can be using the server


def aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def lock(db: Session, ws: Workspace) -> None:
    """Re-read the row (another session may have changed it) and, on Postgres, lock it until commit, so a route, the
    outbox and the tick never act on the same workspace at the same time."""
    if db.get_bind().dialect.name == "postgresql":
        db.refresh(ws, with_for_update=True)
    else:
        db.refresh(ws)


def audit(db: Session, ws: Workspace, action: str, actor_id: str | None = None, details: dict | None = None,
          from_state: str | None = None, to_state: str | None = None) -> None:
    """Append one row. `details` is shown to every member: no names, file names, keys or provider error bodies."""
    db.add(WorkspaceEvent(workspace_id=ws.id, actor_id=actor_id, action=action, from_state=from_state,
                          to_state=to_state, details=details or {}))


def transition(db: Session, ws: Workspace, to: str, action: str, actor_id: str | None = None,
               details: dict | None = None) -> None:
    if to not in TRANSITIONS.get(ws.state, set()):
        raise Conflict(f"cannot go from {ws.state} to {to}")
    frm = ws.state
    ws.state = to
    if to in FINISHED_STATES:
        ws.live_key = None  # the group may start another workspace
    audit(db, ws, action, actor_id, details, frm, to)
    db.flush()
    events.publish(db, "workspaces.state_changed", {"workspace_id": ws.id, "group_id": ws.group_id,
                                                    "from": frm, "to": to, "action": action})


def happened(db: Session, ws: Workspace, action: str, since: datetime | None = None) -> bool:
    q = select(WorkspaceEvent.id).where(WorkspaceEvent.workspace_id == ws.id, WorkspaceEvent.action == action)
    if since is not None:
        q = q.where(WorkspaceEvent.created_at >= since)
    return db.scalar(q.limit(1)) is not None


def members(db: Session, group_id: str) -> dict[str, str]:
    """Current human members of the group: {user_id: role}. One query."""
    rows = db.execute(select(GroupMember.user_id, GroupMember.role).join(User, User.id == GroupMember.user_id).where(
        GroupMember.group_id == group_id, GroupMember.left_at.is_(None), User.is_agent.is_(False))).all()
    return {uid: role for uid, role in rows}


def admins(db: Session, group_id: str) -> list[str]:
    return sorted(uid for uid, role in members(db, group_id).items() if role == "admin")


def tell(db: Session, user_id: str, ws: Workspace, kind: str, title: str, body: str) -> None:
    """One alert that opens this workspace."""
    notify(db, user_id, kind, title, body,
           {"workspace_id": ws.id, "group_id": ws.group_id, "link": f"/workspaces?w={ws.id}"})


def notify_admins(db: Session, ws: Workspace, kind: str, title: str, body: str, skip: str | None = None) -> None:
    for uid in admins(db, ws.group_id):
        if uid != skip:
            tell(db, uid, ws, kind, title, body)


def notify_members(db: Session, ws: Workspace, kind: str, title: str, body: str) -> None:
    for uid in sorted(members(db, ws.group_id)):
        tell(db, uid, ws, kind, title, body)


def why_not_renewed(db: Session, ws: Workspace) -> str | None:
    """A server nobody uses any more must not keep spending the group's money."""
    group = db.get(Group, ws.group_id)
    if group is None or not members(db, ws.group_id):
        return "nobody is left in the group"
    if group.status == "archived":
        return "the group is archived"
    return None
