"""Keys held by people, and what happens to them (and to everything else a person has here) when that person leaves the
group, stops being an admin, is banned or deletes their account."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from . import costs, devices, provision, states
from . import keys as keymod
from .models import (
    EnrolmentToken,
    ExportRequest,
    Sponsorship,
    UsageReport,
    Workspace,
    WorkspaceEvent,
    WorkspaceKey,
)

DELETED = "deleted"  # stands in for the id of a deleted account in the audit trail


# ---- keys --------------------------------------------------------------------------------------------------------

def _key(db: Session, ws: Workspace, user_id: str) -> WorkspaceKey | None:
    return db.scalar(select(WorkspaceKey).where(WorkspaceKey.workspace_id == ws.id, WorkspaceKey.user_id == user_id))


def check_admin_keys(db: Session, group_id: str, actor_id: str, admin_keys: list[dict]) -> None:
    """The keys a workspace starts with. Nobody can register a key in another person's name."""
    if not admin_keys:
        raise BadRequest("at least one admin public key is required")
    current = states.members(db, group_id)
    for k in admin_keys:
        if current.get(k.get("user_id", "")) != "admin":
            raise BadRequest("keys may only be registered for group admins")
        if k["user_id"] != actor_id:
            raise BadRequest("each admin registers their own key")
        keymod.parse_public_key(k.get("public_key", ""))


def store_key(db: Session, ws: Workspace, user_id: str, public_key: str) -> WorkspaceKey:
    raw = keymod.parse_public_key(public_key)
    row = _key(db, ws, user_id)
    if row is None:
        row = WorkspaceKey(workspace_id=ws.id, user_id=user_id)
        db.add(row)
    row.age_recipient = keymod.to_age_recipient(raw)
    row.fingerprint = keymod.fingerprint(raw)
    db.flush()
    return row


def _is_set_up(ws: Workspace) -> bool:
    """The server already made its recovery bundle: a key change needs `agora-rekey` on the server."""
    return ws.paid_until is not None or (ws.provider == "own_server" and ws.state in states.UP_STATES)


def _keys_changed(ws: Workspace) -> None:
    if _is_set_up(ws):
        ws.keys_changed_at = utcnow()


def register_key(db: Session, ws: Workspace, user_id: str, public_key: str) -> WorkspaceKey:
    groups.require_group_admin(db, ws.group_id, user_id)
    row = store_key(db, ws, user_id, public_key)
    _keys_changed(ws)
    states.audit(db, ws, "key_registered", user_id, {"fingerprint": row.fingerprint})
    db.flush()
    return row


def remove_key(db: Session, ws: Workspace, user_id: str, actor_id: str) -> None:
    if user_id != actor_id:
        groups.require_group_admin(db, ws.group_id, actor_id)
    row = _key(db, ws, user_id)
    if row is None:
        raise NotFound("no key registered")
    others = [r for r in provision.recipients(db, ws) if r != row.age_recipient]
    if not others:
        raise Conflict("this is the last admin key: add another one first")
    db.delete(row)
    _keys_changed(ws)
    states.audit(db, ws, "key_removed", actor_id, {"fingerprint": row.fingerprint})
    db.flush()


def recipients_file(db: Session, ws: Workspace) -> dict:
    """What an admin runs on the server after the keys changed. Public keys only."""
    return {"path": "/etc/agora/recipients.txt", "content": "\n".join(provision.recipients(db, ws)) + "\n",
            "apply_with": "sudo agora-rekey recipients.txt", "changed_at": _iso(ws.keys_changed_at),
            "note": "agora-rekey makes a new disk passphrase and encrypts the recovery bundle to the admins in this "
                    "file only. The app passwords inside the bundle stay the same: change them in each app if someone "
                    "who knew them has left."}


def keys_applied(db: Session, ws: Workspace, actor_id: str) -> None:
    ws.keys_changed_at = None
    states.audit(db, ws, "keys_applied", actor_id)
    db.flush()


def _iso(dt: datetime | None) -> str | None:
    at = states.aware(dt)
    return at.isoformat() if at else None


# ---- someone leaves ------------------------------------------------------------------------------------------------

def _drop_key(db: Session, ws: Workspace, user_id: str, why: str) -> None:
    row = _key(db, ws, user_id)
    if row is None:
        return
    db.delete(row)
    _keys_changed(ws)
    states.audit(db, ws, "key_removed", None, {"fingerprint": row.fingerprint, "reason": why})
    db.flush()
    if _is_set_up(ws):
        body = ("Someone who could open the server's recovery bundle is no longer a group admin. Make a new one on the "
                "server: the workspace page shows how.")
        if not provision.recipients(db, ws):
            body = "Nobody in the group holds a registered key now. " + body
        states.notify_admins(db, ws, "workspaces.rekey", "Change the workspace's recovery key", body)


def admin_demoted(db: Session, group_id: str, user_id: str) -> None:
    for ws in _live(db, group_id):
        _drop_key(db, ws, user_id, "no longer an admin")


def _live(db: Session, group_id: str) -> list[Workspace]:
    return list(db.scalars(select(Workspace).where(Workspace.group_id == group_id,
                                                   Workspace.state.in_(states.LIVE_STATES))))


def member_left(db: Session, group_id: str, user_id: str) -> int:
    """Take away everything this person had in the group's workspace: key, devices, cost share, sponsorships (both
    ways), open export requests and unused enrolment codes. Idempotent. Returns how many devices were cut off."""
    for ws in _live(db, group_id):
        _drop_key(db, ws, user_id, "left the group")
        if costs.drop_member(db, ws, user_id):
            states.audit(db, ws, "billing_split_changed", None, {"mode": ws.billing_split["mode"],
                                                                 "reason": "a member left"})
            states.notify_admins(db, ws, "workspaces.share_changed", "Workspace costs: a payer left",
                                 "Someone who paid a share left the group. Check who pays what.")
        stopped = db.execute(update(Sponsorship).where(
            Sponsorship.workspace_id == ws.id, Sponsorship.active.is_(True),
            or_(Sponsorship.sponsor_user_id == user_id, Sponsorship.beneficiary_user_id == user_id))
            .values(active=False).execution_options(synchronize_session="fetch")).rowcount
        if stopped:
            states.audit(db, ws, "sponsorship_revoked", None, {"count": stopped, "reason": "a member left"})
        db.execute(update(ExportRequest).where(ExportRequest.workspace_id == ws.id, ExportRequest.user_id == user_id,
                                               ExportRequest.status == "requested")
                   .values(status="cancelled").execution_options(synchronize_session="fetch"))
        tokens = db.execute(update(EnrolmentToken).where(
            EnrolmentToken.workspace_id == ws.id, EnrolmentToken.created_by == user_id,
            EnrolmentToken.used_at.is_(None)).values(used_at=utcnow())
            .execution_options(synchronize_session="fetch")).rowcount
        if tokens and ws.state == "enrolling":
            states.notify_admins(db, ws, "workspaces.enrol_again", "Make a new install script",
                                 "The admin who made the server's install script left the group, so it no longer works.")
    return devices.revoke_for(db, user_id, group_id, "member_left")


def finished(db: Session, ws: Workspace) -> None:
    """The workspace ended or was detached: devices off the network, and nothing kept that has no use any more."""
    devices.revoke_all(db, ws)
    db.execute(delete(WorkspaceKey).where(WorkspaceKey.workspace_id == ws.id))
    db.execute(delete(EnrolmentToken).where(EnrolmentToken.workspace_id == ws.id))
    db.execute(update(Sponsorship).where(Sponsorship.workspace_id == ws.id).values(active=False)
               .execution_options(synchronize_session="fetch"))
    db.execute(update(ExportRequest).where(ExportRequest.workspace_id == ws.id, ExportRequest.status == "requested")
               .values(status="cancelled").execution_options(synchronize_session="fetch"))


def erase(db: Session, user_id: str) -> None:
    """Account deletion. The audit trail stays (it is the group's), without the person's id."""
    touched = {ws.group_id for ws in db.scalars(select(Workspace).where(Workspace.id.in_(_workspaces_of(db, user_id))))}
    for gid in touched:
        member_left(db, gid, user_id)
    devices.revoke_for(db, user_id, None, "account_deleted")
    devices.forget(db, user_id)
    for ws in db.scalars(select(Workspace).where(Workspace.id.in_(_split_mentions(db, user_id)))):
        costs.drop_member(db, ws, user_id)
    db.execute(delete(WorkspaceKey).where(WorkspaceKey.user_id == user_id))
    db.execute(delete(ExportRequest).where(ExportRequest.user_id == user_id))
    db.execute(delete(UsageReport).where(UsageReport.user_id == user_id))
    db.execute(delete(EnrolmentToken).where(EnrolmentToken.created_by == user_id))
    db.execute(delete(Sponsorship).where(or_(Sponsorship.sponsor_user_id == user_id,
                                             Sponsorship.beneficiary_user_id == user_id)))
    for e in db.scalars(select(WorkspaceEvent).where(WorkspaceEvent.action == "sponsorship_added")):
        if (e.details or {}).get("beneficiary") == user_id:  # written by older versions
            e.details = {k: v for k, v in e.details.items() if k != "beneficiary"}
    for col in (WorkspaceEvent.actor_id, Workspace.created_by, Workspace.end_requested_by):
        db.execute(update(col.class_).where(col == user_id).values({col.key: DELETED})
                   .execution_options(synchronize_session="fetch"))
    db.flush()


def _split_mentions(db: Session, user_id: str) -> list[str]:
    rows = db.execute(select(Workspace.id, Workspace.billing_split)).all()
    return [i for i, s in rows if s and (s.get("payer_id") == user_id or user_id in (s.get("shares") or {}))]


def _workspaces_of(db: Session, user_id: str) -> set[str]:
    ids: set[str] = set(_split_mentions(db, user_id))
    for col, who in ((WorkspaceKey.workspace_id, WorkspaceKey.user_id == user_id),
                     (EnrolmentToken.workspace_id, EnrolmentToken.created_by == user_id),
                     (ExportRequest.workspace_id, ExportRequest.user_id == user_id),
                     (Sponsorship.workspace_id, or_(Sponsorship.sponsor_user_id == user_id,
                                                    Sponsorship.beneficiary_user_id == user_id))):
        ids |= set(db.scalars(select(col).where(who)))
    return ids
