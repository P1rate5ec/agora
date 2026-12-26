"""People and groups going away while a room is open, and one member's own data (export, account deletion)."""
from __future__ import annotations

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from agora.core.groups import member_ids

from . import service
from .common import audit, iso, lock_session, notify_admins
from .models import AuditEntry, ExportRequest, GroundRun, GroundSession, ManifestItem

DELETED = "deleted"
LIVE = ("proposed", "open", "failed")
EXPORT_LIMIT = 5000


def _live_sessions(db: Session, group_id: str) -> list[GroundSession]:
    return list(db.execute(select(GroundSession).where(
        GroundSession.status.in_(LIVE),
        or_(GroundSession.group_a_id == group_id, GroundSession.group_b_id == group_id))).scalars())


def lapse(db: Session, user_id: str, group_id: str | None = None) -> int:
    """Someone left a group or is no longer its admin: their signatures and approvals that still wait for the other
    side stop counting, and their group is asked again. (Released results and finished runs stay as they were.)"""
    if not user_id:
        return 0
    n = 0
    seen: set[str] = set()
    decided = select(AuditEntry.session_id).where(
        AuditEntry.actor_id == user_id, AuditEntry.action.in_(("export_signed", "run_proposed", "run_approved")))
    for sid in db.execute(select(GroundSession.id).where(GroundSession.id.in_(decided),
                                                         GroundSession.status == "open")).scalars().all():
        s = lock_session(db, sid)
        waiting = [(ExportRequest, "signatures", "export_id", "signature_lapsed", "pending"),
                   (GroundRun, "approvals", "run_id", "approval_lapsed", "proposed")]
        for model, col, key, action, status in waiting:
            for row in db.execute(select(model).where(model.session_id == sid, model.status == status)
                                  .execution_options(populate_existing=True)).scalars():
                given = dict(getattr(row, col) or {})
                gone = [g for g, d in given.items() if d.get("user_id") == user_id and group_id in (None, g)]
                for g in gone:
                    del given[g]
                    audit(db, sid, "system", action, {key: row.id, "group_id": g}, g)
                if gone:
                    setattr(row, col, given)
                    n += 1
                    seen |= {f"{sid}|{g}" for g in gone}
        db.flush()
        for g in sorted(x.split("|", 1)[1] for x in seen if x.startswith(f"{sid}|")):
            notify_admins(db, [g], "neutralground.signature_lapsed",
                          "A signature for Neutral Ground no longer counts: another admin must sign",
                          {"session_id": s.id}, skip={user_id})
    return n


def member_left(db: Session, group_id: str, user_id: str) -> None:
    if not group_id or not user_id:
        return
    lapse(db, user_id, group_id)
    if not member_ids(db, group_id, humans_only=True):
        group_gone(db, group_id)  # nobody is left who could sign or wipe


def group_gone(db: Session, group_id: str) -> None:
    if not group_id:
        return
    for s in _live_sessions(db, group_id):
        other = s.group_b_id if s.group_a_id == group_id else s.group_a_id
        service.close(db, s, "group_closed")
        notify_admins(db, [other], "neutralground.closed", "A Neutral Ground room was closed: the other group has closed",
                      {"session_id": s.id})


def delete_user_data(db: Session, user_id: str) -> None:
    """Account deletion. The groups' room and record stay (they belong to the groups); every link to the person goes.
    Files they uploaded belong to their group and are wiped with the room."""
    lapse(db, user_id)
    for sid in db.execute(select(GroundSession.id).where(GroundSession.invited_user_id == user_id)).scalars().all():
        s = lock_session(db, sid)
        if s.status == "proposed":
            s.status = "cancelled"
            audit(db, sid, "system", "cancelled")
        s.invited_user_id = None
    touched = set(db.execute(select(AuditEntry.session_id).where(AuditEntry.actor_id == user_id)).scalars())
    for col in (GroundSession.opened_by, GroundSession.accepted_a_by, GroundSession.accepted_b_by, ManifestItem.user_id,
                ExportRequest.requested_by, GroundRun.requested_by, AuditEntry.actor_id):
        db.execute(update(col.class_).where(col == user_id).values({col.key: DELETED})
                   .execution_options(synchronize_session="fetch"))
    for model, name in ((ExportRequest, "signatures"), (GroundRun, "approvals")):
        if not touched:
            break
        for row in db.execute(select(model).where(model.session_id.in_(touched))).scalars():
            given = getattr(row, name) or {}
            if any(d.get("user_id") == user_id for d in given.values()):
                setattr(row, name, {g: {**d, "user_id": DELETED} if d.get("user_id") == user_id else d
                                    for g, d in given.items()})
    db.flush()


def export_user_data(db: Session, user_id: str) -> dict:
    """What this module holds about one member: their own actions and files' names, never the other side's."""
    def rows(q):
        return db.execute(q.limit(EXPORT_LIMIT)).scalars()

    return {
        "sessions": [{"session_id": s.id, "purpose": s.purpose, "status": s.status, "opened": s.opened_by == user_id,
                      "accepted": s.accepted_b_by == user_id, "invited": s.invited_user_id == user_id,
                      "created_at": iso(s.created_at)}
                     for s in rows(select(GroundSession).where(or_(
                         GroundSession.opened_by == user_id, GroundSession.accepted_b_by == user_id,
                         GroundSession.invited_user_id == user_id)))],
        "files_listed": [{"session_id": i.session_id, "name": i.name, "sha256": i.sha256, "listed_at": iso(i.created_at)}
                         for i in rows(select(ManifestItem).where(ManifestItem.user_id == user_id))],
        "export_requests": [{"session_id": e.session_id, "summary": e.summary, "status": e.status,
                             "name": e.artifact_name if not e.run_id or e.status == "released" else None,
                             "requested_at": iso(e.created_at)}
                            for e in rows(select(ExportRequest).where(ExportRequest.requested_by == user_id))],
        "programs": [{"session_id": r.session_id, "summary": r.summary, "program": r.program, "status": r.status,
                      "proposed_at": iso(r.created_at)}
                     for r in rows(select(GroundRun).where(GroundRun.requested_by == user_id))],
        "actions": [{"session_id": a.session_id, "action": a.action, "at": iso(a.created_at)}
                    for a in rows(select(AuditEntry).where(AuditEntry.actor_id == user_id)
                                  .order_by(AuditEntry.created_at))],
    }
