"""Functions other modules (and the worker) may call."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups

from . import circles, release
from .models import NMCircle, NMCircleGroup, NMReport, NMResult, NMSettings

FakeRunner = release.FakeRunner
AgentRunner = release.AgentRunner


def run_test(db: Session, user_id: str, group_id: str, test_id: str, runner: release.AgentRunner) -> dict[str, Any]:
    """Run a released test against `runner` (a houseexam ModelRunner works: it has `answer(question)`). Records pass/fail only."""
    return release.run_test(db, user_id, group_id, test_id, runner)


def evaluate(test: dict[str, Any], output: str) -> bool:
    return release.evaluate(test, output)


def release_due(db: Session, now: datetime | None = None) -> dict[str, int]:
    purge_orphans(db)
    return release.release_due(db, now)


PERIODIC_JOBS = [("nearmiss.release_due", release_due, 3600)]


def _row(r: Any) -> dict[str, Any]:
    return {c.name: getattr(r, c.name) for c in r.__table__.columns}


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    seats = db.execute(select(NMCircleGroup).where(
        (NMCircleGroup.invited_by == user_id) | (NMCircleGroup.answered_by == user_id))).scalars()
    return {"reports": [_row(r) for r in db.execute(select(NMReport).where(NMReport.filed_by == user_id)).scalars()],
            "results": [_row(r) for r in db.execute(select(NMResult).where(NMResult.reported_by == user_id)).scalars()],
            "circles_created": [{"name": c.name, "group_id": c.owner_group_id} for c in db.execute(
                select(NMCircle).where(NMCircle.created_by == user_id)).scalars()],
            "circle_invitations": [{"circle_id": s.circle_id, "group_id": s.group_id, "status": s.status}
                                   for s in seats]}


def purge_group(db: Session, group_id: str) -> None:
    """A group that is gone: its circles, what it shared, its answers and its place in other circles."""
    for cid in db.execute(select(NMCircle.id).where(NMCircle.owner_group_id == group_id)).scalars().all():
        circles.destroy(db, cid)
    ids = list(db.execute(select(NMReport.id).where(
        (NMReport.group_id == group_id) | (NMReport.pool_key == f"group:{group_id}"))).scalars())
    if ids:
        db.execute(delete(NMResult).where(NMResult.report_id.in_(ids)))
        db.execute(delete(NMReport).where(NMReport.id.in_(ids)))
    db.execute(delete(NMResult).where(NMResult.group_id == group_id))
    db.execute(delete(NMCircleGroup).where(NMCircleGroup.group_id == group_id))
    db.execute(delete(NMSettings).where(NMSettings.group_id == group_id))
    db.flush()


def purge_orphans(db: Session) -> int:
    ids = set(db.execute(select(NMReport.group_id).distinct()).scalars())
    ids |= set(db.execute(select(NMCircleGroup.group_id).distinct()).scalars())
    gone = [g for g in ids if not core_groups.member_ids(db, g, humans_only=True)]
    for g in gone:
        purge_group(db, g)
    return len(gone)


def delete_user_data(db: Session, user_id: str) -> None:
    for g in core_groups.groups_of(db, user_id):
        if not [u for u in core_groups.member_ids(db, g.id, humans_only=True) if u != user_id]:
            purge_group(db, g.id)
    ids = list(db.execute(select(NMReport.id).where(NMReport.filed_by == user_id)).scalars())
    if ids:
        db.execute(delete(NMResult).where(NMResult.report_id.in_(ids)))
        db.execute(delete(NMReport).where(NMReport.id.in_(ids)))
    db.execute(delete(NMResult).where(NMResult.reported_by == user_id))
    for c in db.execute(select(NMCircle).where(NMCircle.created_by == user_id)).scalars():
        c.created_by = ""
    for s in db.execute(select(NMCircleGroup).where(
            (NMCircleGroup.invited_by == user_id) | (NMCircleGroup.answered_by == user_id))).scalars():
        s.invited_by = "" if s.invited_by == user_id else s.invited_by
        s.answered_by = "" if s.answered_by == user_id else s.answered_by
    db.flush()


def stats(db: Session) -> dict[str, int]:
    """Counts only: do teams share, do tests reach others, do they get run?"""
    def n(model: type, *where: Any) -> int:
        return db.execute(select(func.count()).select_from(model).where(*where)).scalar_one()

    return {"teams_sharing": db.execute(select(func.count(func.distinct(NMReport.group_id)))).scalar_one(),
            "reports": n(NMReport), "tests_released": n(NMReport, NMReport.released_at.is_not(None)),
            "circles": n(NMCircle), "results": n(NMResult), "results_failed": n(NMResult, NMResult.passed.is_(False))}
