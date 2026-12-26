"""Switching a module on after it was off for a while (docs/RELEASE.md, "Switching on after a pause").

While a module is off nobody can act in it, but its rows stay: deadlines pass, reminders fall due, outbound work waits
(`sideeffects`: held). Without care the first worker pass after it is switched on would do all of that at once. So the
worker keeps one row per non-core module in `core_job_runs`, named `release:<module>`:

    last_status       "on" | "off", as the last worker pass saw it
    last_finished_at  when the module went off (or was first seen off)
    last_started_at   when it was switched on again
    locked_until      the end of its quiet time

At the start of every pass `begin_pass` compares them with the release registry. A module that was "off" and runs now
is RESUMED, in one transaction, before any of its jobs or held side effects may run (if that fails, they wait for the
next pass):
1. Held side effects older than LATE: "drop" kinds are closed unsent, "keep" kinds stay (manifest `late_side_effects`;
   a kind that is not listed is dropped). A module may define `api.on_late_side_effect(db, kind, payload)` to put its
   own row right when one is dropped.
2. Its old unread notifications are marked read: months-old news must not light up the badge.
3. `api.on_switched_on(db, off_since, now)`, when the module has one, moves deadlines nobody could keep.

Then it is QUIET: the first run of each of its jobs, and every job run within QUIET, may change state, but what those
jobs tell members goes to the in-app list only (no push, no e-mail; see notifications.service.deliver; no message in a
group's chat: groups.post_to_group). What members do themselves through the API notifies as always."""
from __future__ import annotations

import importlib
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import release
from .models import JobRun

log = logging.getLogger("agora.release")

PREFIX = "release:"
LATE = timedelta(hours=24)  # held work younger than this is still wanted
QUIET = timedelta(minutes=10)  # jobs that work through a backlog in batches have several runs
QUIET_KEY = "agora.quiet"  # set in `Session.info` while a quiet job runs


def aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


def is_quiet(db: Session) -> bool:
    return bool(db.info.get(QUIET_KEY))


def _switchable() -> list[str]:
    return [n for n, m in release.state().modules.items() if m.channel != "core"]


def _last_job_run(db: Session, module: str, names: list[str]) -> datetime | None:
    """When one of the module's own jobs last ran (jobs that also run while it is off say nothing)."""
    mine = [n for n in names if n not in release.ALWAYS_JOBS]
    if not mine:
        return None
    return aware(db.scalar(select(func.max(JobRun.last_started_at)).where(JobRun.name.in_(mine))))


def late_choice(module: str, kind: str) -> str:
    return release.manifest_entry(module).get("late_side_effects", {}).get(kind, "drop")


def held_rows(db: Session, module: str, before: datetime | None = None) -> list[Any]:
    """Pending side effects of this module (created before `before`), oldest first."""
    from .sideeffects import SideEffect, kinds_of

    kinds = kinds_of(module)
    if not kinds:
        return []
    q = select(SideEffect).where(SideEffect.status == "pending", SideEffect.kind.in_(kinds))
    if before is not None:
        q = q.where(SideEffect.created_at < before)
    return list(db.scalars(q.order_by(SideEffect.created_at)))


def _api(module: str) -> Any:
    try:
        return importlib.import_module(f"agora.modules.{module}.api")
    except ModuleNotFoundError as exc:
        if exc.name == f"agora.modules.{module}.api":
            return None
        raise


def resume(db: Session, module: str, off_since: datetime, now: datetime) -> dict[str, int]:
    """Steps 1-3 of the module docstring. Flushes; the caller commits."""
    api = _api(module)
    out = {"dropped": 0, "kept": 0, "read": 0}
    fix = getattr(api, "on_late_side_effect", None)
    for row in held_rows(db, module, now - LATE):
        if late_choice(module, row.kind) == "keep":
            row.next_attempt_at = now
            out["kept"] += 1
            continue
        if fix is not None:
            fix(db, row.kind, dict(row.payload or {}))
        row.status, row.done_at, row.last_error, row.payload = "done", now, "skipped: too old, module was off", {}
        out["dropped"] += 1
    from agora.modules.notifications import api as notifications

    out["read"] = notifications.mark_module_read(db, module, now - LATE)
    hook = getattr(api, "on_switched_on", None)
    if hook is not None:
        hook(db, off_since, now)
    db.flush()
    return out


def begin_pass(factory: Any, now: datetime, jobs: list[Any]) -> set[str]:
    """Compare the registry with what the last pass saw and resume what was switched on. Returns the modules whose
    jobs must not run in this pass (their resume failed; also held for side effects, `release.hold`)."""
    names: dict[str, list[str]] = {}
    for j in jobs:
        m = release.job_module(j)
        if m is not None:
            names.setdefault(m, []).append(j.name)
    failed: set[str] = set()
    modules = _switchable()
    db: Session = factory()
    try:
        seen = {r.name[len(PREFIX):]: r for r in db.scalars(select(JobRun).where(JobRun.name.startswith(PREFIX)))}
        for m in modules:
            if m not in seen:
                seen[m] = _first_sight(db, m, names.get(m, []), now)
        db.commit()
        for m in modules:
            row, on = seen[m], release.is_running(m)
            if row is not None and not on and row.last_status == "on":
                row.last_status, row.last_finished_at, row.locked_until = "off", now, None
        db.commit()
        waiting = [(m, aware(seen[m].last_finished_at) or now) for m in modules
                   if seen[m] is not None and release.is_running(m) and seen[m].last_status == "off"]
    finally:
        db.close()
    for m, since in waiting:
        if not _resume_once(factory, m, since, now):
            failed.add(m)
    release.hold(failed)
    return failed


def _first_sight(db: Session, m: str, job_names: list[str], now: datetime) -> JobRun | None:
    """The first pass that looks at this module. One that is off counts as off since its last job ran. One that runs is
    taken as running all along, unless its jobs ran once and then stopped for days: it was off."""
    last = _last_job_run(db, m, job_names)
    if release.is_running(m) and (last is None or now - last < timedelta(days=2)):
        row = JobRun(name=PREFIX + m, last_status="on")
    else:
        row = JobRun(name=PREFIX + m, last_status="off", last_finished_at=last or now)
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:  # another worker was first: this pass takes its row
        return db.get(JobRun, PREFIX + m, populate_existing=True)
    return row


def _resume_once(factory: Any, module: str, since: datetime, now: datetime) -> bool:
    db: Session = factory()
    try:
        db.info[QUIET_KEY] = True  # a hook may tell members something: into the list only
        # One worker wins this update; a second one waits for the first one's commit and then finds nothing to do.
        won = db.execute(update(JobRun).where(JobRun.name == PREFIX + module, JobRun.last_status == "off")
                         .values(last_status="on", last_started_at=now, locked_until=now + QUIET))
        if won.rowcount == 1:
            log.info("module %s is on again: %s", module, resume(db, module, since, now))
        db.commit()
        return True
    except Exception:
        db.rollback()
        log.exception("module %s could not be resumed; its jobs wait for the next pass", module)
        return False
    finally:
        db.close()


def quiet_for(db: Session, job: Any, now: datetime) -> bool:
    """Must this run of `job` be quiet? Asked before it is claimed: within QUIET of the switch, or its first run since."""
    m = release.job_module(job)
    row = db.get(JobRun, PREFIX + m) if m is not None else None
    if row is None or row.last_started_at is None:
        return False
    until, resumed = aware(row.locked_until), aware(row.last_started_at)
    if until is not None and now < until:
        return True
    mine = db.get(JobRun, job.name)
    last = aware(mine.last_started_at) if mine is not None else None
    return last is None or last < resumed  # type: ignore[operator]
