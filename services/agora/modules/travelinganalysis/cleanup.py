"""Expiry, deleted accounts, archived groups, and the sweep that deletes code whose package has ended."""
from __future__ import annotations

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from agora.core.errors import Conflict
from agora.core.ids import utcnow

from . import store
from .common import DELETED, OPEN, is_overdue, iso, lock
from .models import AnalysisAudit, AnalysisDataset, AnalysisPackage, AnalysisResult
from .service import drop_code, end


def expire_due(db: Session) -> int:
    ids = db.execute(select(AnalysisPackage.id).where(
        AnalysisPackage.status.in_(OPEN), AnalysisPackage.expires_at <= utcnow())
        .order_by(AnalysisPackage.id).limit(500)).scalars().all()
    n = 0
    for pid in ids:
        try:
            p = lock(db, pid)
        except Conflict:  # a run is going on; the next pass takes it
            continue
        if is_overdue(p):
            end(db, p, "expired", "system")
            n += 1
    return n


def sweep_code(db: Session) -> int:
    """Delete stored code that no open package needs any more (a deletion that failed, a rolled-back request)."""
    ids = store.stored_archives()
    if not ids:
        return 0
    keep = set(db.execute(select(AnalysisPackage.id).where(AnalysisPackage.id.in_(ids),
                                                           AnalysisPackage.status.in_(OPEN))).scalars())
    for pid in set(ids) - keep:
        store.delete_archive(pid)
    return len(set(ids) - keep)


def _close(db: Session, *where: object) -> None:
    for pid in db.execute(select(AnalysisPackage.id).where(AnalysisPackage.status.in_(OPEN), *where)).scalars().all():  # type: ignore[arg-type]
        end(db, lock(db, pid, wait=True), "closed", "system")


def close_for_requester(db: Session, user_id: str) -> None:
    _close(db, AnalysisPackage.requester_id == user_id)


def close_for_group(db: Session, group_id: str) -> None:
    _close(db, AnalysisPackage.owner_group_id == group_id)


def delete_user(db: Session, user_id: str) -> None:
    """Open requests end and their code goes. Released results stay with the data owner without the account's id."""
    close_for_requester(db, user_id)
    for p in db.execute(select(AnalysisPackage).where(AnalysisPackage.requester_id == user_id)).scalars():
        p.requester_id, p.description = DELETED, ""
        drop_code(p)
    db.flush()
    for model, col in ((AnalysisPackage, "reviewed_by"), (AnalysisResult, "decided_by"), (AnalysisAudit, "actor_id"),
                       (AnalysisDataset, "created_by")):
        db.execute(update(model).where(getattr(model, col) == user_id).values({col: DELETED}))
    db.flush()


def export_user(db: Session, user_id: str) -> dict:
    sent = db.execute(select(AnalysisPackage).where(AnalysisPackage.requester_id == user_id)
                      .order_by(AnalysisPackage.created_at)).scalars().all()
    released = {r.package_id: r for r in db.scalars(select(AnalysisResult).where(
        AnalysisResult.package_id.in_([p.id for p in sent]), AnalysisResult.status == "released"))}
    reviewed = db.execute(select(AnalysisPackage).where(or_(
        AnalysisPackage.reviewed_by == user_id, AnalysisPackage.id.in_(
            select(AnalysisResult.package_id).where(AnalysisResult.decided_by == user_id))))).scalars()
    made = db.execute(select(AnalysisDataset).where(AnalysisDataset.created_by == user_id)).scalars()
    acts = db.execute(select(AnalysisAudit).where(AnalysisAudit.actor_id == user_id)
                      .order_by(AnalysisAudit.created_at)).scalars()
    return {
        "sent": [{"package_id": p.id, "title": p.title, "description": p.description, "manifest": p.manifest,
                  "code_sha256": p.code_sha256, "code_files": p.code_files,
                  "status": "approved" if p.status == "ran" else p.status, "created_at": iso(p.created_at),
                  "result": {"columns": released[p.id].columns, "rows": released[p.id].rows}
                  if p.id in released else None} for p in sent],
        "decided_for_a_group": [{"package_id": p.id, "title": p.title, "note": p.review_note if p.reviewed_by == user_id
                                 else ""} for p in reviewed],
        "datasets_created": [{"dataset_id": d.id, "title": d.title} for d in made],
        "actions": [{"package_id": a.package_id, "action": a.action, "at": iso(a.created_at)} for a in acts],
    }
