"""Training runs. A request only writes a `queued` row; the worker job `ftlabs.run_training` starts it, follows it and
records how it ended. Each pass claims a row with a lease, so two workers never handle the same run at once."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import new_id, utcnow

from . import exams, failures, training
from .common import (
    aware,
    is_group_admin,
    is_staff,
    jobs_of,
    lock,
    record,
    require_staff,
    sync_status,
    tell_group,
    tell_staff,
)
from .models import Engagement, TrainingJob
from .storage import model_key

log = logging.getLogger("agora.ftlabs")
LEASE = timedelta(minutes=5)
MAX_ATTEMPTS = 3
MAX_JOBS = 50
LIVE = ("queued", "running")


# ---- people ------------------------------------------------------------------------------------------------------
def submit(db: Session, p: Principal, e: Engagement, spec: dict) -> TrainingJob:
    from . import sources

    require_staff(db, p, e)
    e = lock(db, e)
    if e.status in ("requested", "scoped"):
        raise Conflict("The group must agree to the plan first.")
    if e.status not in ("agreed", "training", "trained"):
        raise Conflict("This engagement no longer takes training runs.")
    if any(j.status in LIVE for j in jobs_of(db, e)):
        raise Conflict("A training run is already waiting or running. Stop it first.")
    if len(jobs_of(db, e)) >= MAX_JOBS:
        raise Conflict(f"An engagement can have {MAX_JOBS} training runs.")
    given = str(spec.get("base_model") or "").strip()
    if given and given != e.base_model:
        raise BadRequest("The run must use the starting model the group agreed to.")
    try:
        clean = training.validate_spec({**(e.plan_spec or {}), **spec, "base_model": e.base_model})
    except (ValueError, TypeError) as exc:
        raise BadRequest(str(exc)) from exc
    data = sources.usable(db, e)
    if not data:
        raise Conflict("Register at least one data source with permission first.")
    backend = training.get_backend()
    if not backend.practice:
        if e.training_location != "agora_managed":
            raise Conflict("The plan keeps the data on the group's own workspace, where Agora cannot train yet.")
        missing = [s.descriptor.get("name", "") for s in data if not sources.file_ready(e, s)]
        if missing:
            raise Conflict(f"These files are not on the training computer yet: {', '.join(missing)}.")
    problem = backend.problem(clean)
    if problem:
        raise Conflict(failures.text(problem))
    job = TrainingJob(engagement_id=e.id, spec=clean, estimate=training.estimate(clean), submitted_by=p.user_id,
                      sources=[{"source_id": s.id, "sha256": s.sha256} for s in data], terms_version=e.terms_version,
                      backend=backend.name, practice=backend.practice, status="queued", next_attempt_at=utcnow())
    db.add(job)
    db.flush()
    sync_status(db, e)
    record(db, e, "training_queued", p.user_id)
    tell_group(db, e, "training", "Training is planned", "It starts as soon as the training computer is free.", skip=p.user_id)
    return job


def get_job(db: Session, e: Engagement, jid: str) -> TrainingJob:
    j = db.get(TrainingJob, jid)
    if j is None or j.engagement_id != e.id:
        raise NotFound("training run not found")
    return j


def cancel(db: Session, p: Principal, e: Engagement, jid: str) -> TrainingJob:
    if not (is_staff(db, p, e.lab_id) or is_group_admin(db, e.group_id, p.user_id)):
        raise Forbidden("Only a group admin or the lab can stop training.")
    e = lock(db, e)
    job = get_job(db, e, jid)
    if job.status not in LIVE:
        raise Conflict("This run has already ended.")
    _stop(job)
    sync_status(db, e)
    record(db, e, "training_stopped", p.user_id)
    tell_group(db, e, "training", "Training was stopped", skip=p.user_id)
    tell_staff(db, e, "training", "Training was stopped", skip=p.user_id)
    return job


def retry(db: Session, p: Principal, e: Engagement, jid: str) -> TrainingJob:
    """Staff run a failed or stopped job again with the same settings and today's permitted data."""
    job = get_job(db, e, jid)
    if job.status not in ("failed", "cancelled"):
        raise Conflict("Only a run that failed or was stopped can be tried again.")
    return submit(db, p, e, {k: v for k, v in job.spec.items() if k != "base_model"})


def _stop(job: TrainingJob, code: str = "") -> None:
    """A waiting run ends at once; a running one is asked to stop, and the worker records when it did."""
    job.cancel_requested, job.failure_code = True, code
    if job.status == "queued":
        job.status, job.finished_at = "cancelled", utcnow()


def stop_all(db: Session, e: Engagement) -> None:
    for j in jobs_of(db, e):
        if j.status in LIVE:
            _stop(j)
    db.flush()


def on_source_withdrawn(db: Session, e: Engagement, source_id: str) -> list[str]:
    """Stop runs that use the source and retire the models made from it. Returns the ids of those models."""
    removed = []
    for j in jobs_of(db, e):
        if source_id not in {s.get("source_id") for s in j.sources or []}:
            continue
        if j.status in LIVE:
            _stop(j, "data_withdrawn")
        elif j.status == "succeeded":
            j.status, j.failure_code = "removed", "data_withdrawn"
            removed.append(j.id)
    db.flush()
    return removed


def queue_position(db: Session, job: TrainingJob) -> int:
    """1 = next in line."""
    if job.status != "queued":
        return 0
    return 1 + db.scalar(select(func.count()).select_from(TrainingJob).where(
        TrainingJob.status == "queued", TrainingJob.created_at < job.created_at))


# ---- the worker --------------------------------------------------------------------------------------------------
def _claim(db: Session, job_id: str, now: datetime) -> TrainingJob | None:
    """Take the row for this pass: one conditional UPDATE, so a second worker gets nothing."""
    from agora.jobs import commit_point

    owner = new_id()[:16]
    got = db.execute(update(TrainingJob).where(
        TrainingJob.id == job_id, TrainingJob.status.in_(LIVE),
        or_(TrainingJob.lease_until.is_(None), TrainingJob.lease_until < now))
        .values(lease_owner=owner, lease_until=now + LEASE).execution_options(synchronize_session=False)).rowcount
    commit_point(db)
    if got != 1:
        return None
    return db.scalars(select(TrainingJob).where(TrainingJob.id == job_id, TrainingJob.lease_owner == owner)
                      .execution_options(populate_existing=True)).first()


def _run_of(job: TrainingJob) -> training.Run:
    return training.Run(job_id=job.id, engagement_id=job.engagement_id, attempt=job.attempts, spec=job.spec,
                        sources=tuple(job.sources or ()), started_at=aware(job.started_at))


def run_due(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Worker job: follow running jobs, then start waiting ones while the training computer has room."""
    from agora.jobs import commit_point

    now = now or utcnow()
    backend = training.get_backend()
    out = {"started": 0, "running": 0, "succeeded": 0, "failed": 0, "cancelled": 0}
    for jid in db.scalars(select(TrainingJob.id).where(TrainingJob.status == "running").order_by(TrainingJob.created_at)).all():
        _step(db, jid, now, backend, out)
        commit_point(db)
    busy = db.scalar(select(func.count()).select_from(TrainingJob).where(TrainingJob.status == "running")) or 0
    waiting = db.scalars(select(TrainingJob.id).where(
        TrainingJob.status == "queued", or_(TrainingJob.next_attempt_at.is_(None), TrainingJob.next_attempt_at <= now))
        .order_by(TrainingJob.created_at).limit(max(0, backend.max_running - busy))).all()
    for jid in waiting:
        _step(db, jid, now, backend, out)
        commit_point(db)
    return out


def _step(db: Session, job_id: str, now: datetime, backend: training.TrainingBackend, out: dict[str, int]) -> None:
    job = _claim(db, job_id, now)
    if job is None:
        return
    owner = job.lease_owner
    e = db.get(Engagement, job.engagement_id)
    if e is None:
        return
    try:
        if job.status == "queued":
            started = _start(db, e, job, now, backend)
            out["started" if started else "failed"] += job.status in ("running", "failed")
        else:
            out[_follow(db, e, job, now, backend)] += 1
    except Exception:
        log.exception("training run %s: this pass failed", job_id)
        db.rollback()
        job = db.get(TrainingJob, job_id)
        e = db.get(Engagement, job.engagement_id) if job else None
        if job is None or e is None:
            return
        if job.status == "queued":
            job.attempts += 1  # the rollback undid this attempt's count
        elif job.backend_ref:
            backend.cancel(job.backend_ref)
        _failed(db, e, job, "lost", now)  # tried again a few times, then reported
        out["failed"] += 1
    if job.lease_owner == owner:  # a pass that outlived its lease leaves the next worker's claim alone
        job.lease_owner, job.lease_until = None, None
    db.flush()


def _still_mine(db: Session, e: Engagement, job: TrainingJob, owner: str | None) -> bool:
    """Lock the engagement and read the run again: a stop, a withdrawn permission or another worker may have come
    first. True while this pass still holds the claim."""
    lock(db, e)
    db.refresh(job)
    return job.lease_owner == owner and job.status in LIVE


def _start(db: Session, e: Engagement, job: TrainingJob, now: datetime, backend: training.TrainingBackend) -> bool:
    from . import sources

    if not _still_mine(db, e, job, job.lease_owner):
        return False
    allowed = {s.id for s in sources.usable(db, e)}
    if any(s.get("source_id") not in allowed for s in job.sources or []):
        _failed(db, e, job, "data_unconfirmed", now)  # e.g. the person who vouched for it left while it waited
        return False
    job.attempts += 1
    job.backend, job.practice = backend.name, backend.practice
    job.status, job.started_at, job.progress = "running", now, 0
    job.backend_ref = backend.start(_run_of(job))[:120]
    db.flush()
    if job.attempts == 1:
        record(db, e, "training_started")
        tell_group(db, e, "training", "Training started", "You will hear when it is done.")
    return True


def _follow(db: Session, e: Engagement, job: TrainingJob, now: datetime, backend: training.TrainingBackend) -> str:
    owner = job.lease_owner
    if job.backend != backend.name:  # the server was switched to another backend meanwhile
        _failed(db, e, job, "unknown", now)
        return "failed"
    if job.cancel_requested:
        backend.cancel(job.backend_ref)
    limit = timedelta(hours=job.spec.get("max_hours", 24))
    started = aware(job.started_at) or now
    prog = backend.poll(job.backend_ref, _run_of(job), now)
    if prog.state == "running":
        if job.cancel_requested and backend.practice:
            prog = training.Progress("cancelled")
        elif now - started > limit and not job.cancel_requested:
            backend.cancel(job.backend_ref)
            _failed(db, e, job, "timeout", now)
            return "failed"
        else:
            job.progress = max(job.progress, prog.percent)
            return "running"
    # Measured before the lock: hashing a large model takes minutes.
    files = training.collect_files(backend.store, e.id, job.id) if prog.state == "succeeded" else {}
    if not _still_mine(db, e, job, owner):
        return "running"  # another worker took over and records the end
    if job.cancel_requested or prog.state == "cancelled":
        job.status, job.finished_at = "cancelled", now
        backend.store.delete_tree(model_key(e.id, job.id))
        sync_status(db, e)
        return "cancelled"
    if prog.state == "succeeded":
        return _succeeded(db, e, job, prog, files, now, backend)
    _failed(db, e, job, prog.code or "unknown", now)
    return job.status if job.status == "failed" else "running"


def _succeeded(db: Session, e: Engagement, job: TrainingJob, prog: training.Progress, files: dict[str, dict],
               now: datetime, backend: training.TrainingBackend) -> str:
    """The files are measured in the store here; a backend's own claims about them are not used."""
    weights = files.get(prog.weights_file)
    if weights is None or not training.weights_readable(backend.store, e.id, job.id, files):
        _failed(db, e, job, "weights_mismatch", now)
        return "failed"
    job.status, job.progress, job.finished_at, job.failure_code = "succeeded", 100, now, ""
    job.result = {"metrics": training.public_metrics(prog.metrics), "files": files, "weights_file": prog.weights_file,
                  "weights_sha256": weights["sha256"]}
    db.flush()
    sync_status(db, e)
    record(db, e, "training_done", None, "practice" if job.practice else "")
    body = "This was a practice run: no real model was trained." if job.practice else "Next: check how good it is."
    if e.acceptance_mode == "exam" and exams.available():
        body += " Run the agreed exam on it."
    tell_group(db, e, "training", "Training is done", body)
    tell_staff(db, e, "training", "Training is done", body)
    return "succeeded"


def _failed(db: Session, e: Engagement, job: TrainingJob, code: str, now: datetime) -> None:
    if code in failures.RETRY_CODES and job.attempts < MAX_ATTEMPTS and not job.cancel_requested:
        job.status, job.next_attempt_at, job.progress = "queued", now + timedelta(minutes=2 ** job.attempts), 0
        db.flush()
        return
    job.status, job.finished_at = "cancelled" if job.cancel_requested else "failed", now
    job.failure_code = job.failure_code or code
    training.get_backend().store.delete_tree(model_key(e.id, job.id))  # nothing half-made or withdrawn is kept
    db.flush()
    sync_status(db, e)
    if job.status == "failed":
        record(db, e, "training_failed", None, failures.text(code))
        tell_group(db, e, "training", "Training did not finish", failures.text(code))
        tell_staff(db, e, "training", "Training did not finish", failures.text(code))
