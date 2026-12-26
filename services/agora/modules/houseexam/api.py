"""Functions other modules may call. See README.md."""
from __future__ import annotations

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from . import grading, outbound, providers, runs
from .models import Endpoint, Exam, ExamBundle, ExamItem, ExamRun
from .runners import BuiltinTierRunner, EndpointRunner, FakeRunner, ModelRunner  # noqa: F401 - re-export

bootstrap_ci = grading.bootstrap_ci
EndpointError = outbound.EndpointError


def _counts(r: ExamRun) -> bool:
    """Finished, and either marked by Agora or confirmed by a second member (marks uploaded by one member alone are
    not evidence)."""
    return r.status == "done" and (not r.self_reported or r.confirmed_by is not None)


def get_run(db: Session, run_id: str) -> dict | None:
    """Score summary of a run that counts (see `_counts`), or None. No item content. The caller checks that the
    viewer may see the group's results."""
    from .results import run_dict

    r = db.get(ExamRun, run_id)
    if r is None or not _counts(r):
        return None
    exam = db.get(Exam, r.exam_id)
    return {**run_dict(db, r), "group_id": exam.group_id if exam else None}


def run_passes(db: Session, run_id: str, threshold: float) -> bool:
    r = db.get(ExamRun, run_id)
    return r is not None and _counts(r) and r.score >= threshold


def runs_for_group(db: Session, group_id: str) -> list[dict]:
    """Every run of the group's exams that counts, oldest first."""
    from .results import run_dict

    rows = db.scalars(select(ExamRun).join(Exam, Exam.id == ExamRun.exam_id).where(Exam.group_id == group_id)
                      .order_by(ExamRun.created_at))
    return [{**run_dict(db, r), "group_id": group_id} for r in rows if _counts(r)]


def clean_endpoint_url(url: str) -> str:
    """The checked form of a model endpoint's address (https, public host). BadRequest in plain words otherwise."""
    return outbound.clean_base_url(url)


def endpoint_runner(endpoint_id: str, *, api_style: str, base_url: str, model: str, api_key: str = "",
                    system: str = "") -> EndpointRunner:
    """A runner for a model endpoint another feature keeps itself. Every call goes through the guarded client in
    outbound.py; `answer` raises `EndpointError` (its text is safe to show)."""
    r = EndpointRunner(endpoint_id, api_style, clean_endpoint_url(base_url), model, api_key)
    if system:
        r.system = system
    return r


def run_due(db: Session, now=None) -> int:
    """Job: ask the next questions of every open run."""
    return runs.run_due(db, now)


PERIODIC_JOBS = [("houseexam.run_due", run_due, 60)]


def export_user_data(db: Session, user_id: str) -> dict:
    """What this member did. Questions belong to the group and are exported there, not here."""
    found = list(db.scalars(select(ExamItem).where(or_(ExamItem.created_by == user_id, ExamItem.approved_by == user_id))))
    started = db.scalars(select(ExamRun).where(ExamRun.consent_by == user_id))
    exams = db.scalars(select(Exam).where(Exam.created_by == user_id))
    return {
        "exams_created": [{"id": e.id, "group_id": e.group_id, "title": e.title} for e in exams],
        "items": [{"id": i.id, "exam_id": i.exam_id, "status": i.status, "you_created": i.created_by == user_id,
                   "you_approved": i.approved_by == user_id} for i in found],
        "runs_consented": [{"id": r.id, "exam_id": r.exam_id, "provider": r.provider, "status": r.status,
                            "score": r.score} for r in started],
        "runs_confirmed": list(db.scalars(select(ExamRun.id).where(ExamRun.confirmed_by == user_id))),
        "endpoints_added": [{"id": e.id, "label": e.label, "base_url": e.base_url} for e in
                            db.scalars(select(Endpoint).where(Endpoint.created_by == user_id))],
        "downloads": [{"id": b.id, "exam_id": b.exam_id, "at": b.created_at.isoformat()} for b in
                      db.scalars(select(ExamBundle).where(ExamBundle.issued_to == user_id))],
    }


def delete_user_data(db: Session, user_id: str) -> None:
    """Exams belong to the group; the deleted member's id is removed everywhere. Runs they started stop."""
    db.execute(update(ExamRun).where(ExamRun.consent_by == user_id, ExamRun.status.in_(runs.OPEN))
               .values(status="cancelled", note="the member who started this run left"))
    for column in (Exam.created_by, ExamItem.created_by, ExamItem.approved_by, ExamRun.consent_by, ExamRun.confirmed_by,
                   ExamBundle.issued_to):
        db.execute(update(column.class_).where(column == user_id).values({column.key: "deleted"}))
    providers.forget_user(db, user_id)
