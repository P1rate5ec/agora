"""Programs: one admin proposes, an admin of the other group reads and approves, then it runs sealed. Each file it
writes is held in the room as an export request (exports.py)."""
from __future__ import annotations

import hashlib
import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow

from . import exports
from .common import (
    add_decision,
    audit,
    both_sides,
    check_text,
    decider_side,
    get_session,
    is_open,
    lock_session,
    notify_admins,
    require_open,
    side_of,
    sides,
    standing,
)
from .config import ng_settings
from .container import GroundError, safe_name
from .guards import paused, refuse_if_paused
from .models import GroundRun, GroundSession, ManifestItem
from .provider import RunnableGround, get_provider

log = logging.getLogger("agora.neutralground")
RUN_KIND = "neutralground.run"
MAX_COMMAND_ARGS = 64
MAX_ARG_LEN = 4096
MAX_PROGRAM_BYTES = 60_000  # one argument of a Linux process may be 128 KB
MAX_PROPOSED = 5
MAX_RUNS = 100  # per room: every run tells a little (that it worked, how long it took)
ACTIVE = ("queued", "running")


def runnable() -> RunnableGround:
    p = get_provider()
    if not all(hasattr(p, m) for m in ("stage", "run", "read_output")):
        raise Conflict("this Neutral Ground provider cannot run jobs")
    return p  # type: ignore[return-value]


def slot_of(s: GroundSession, group_id: str) -> str:
    return "a" if group_id == s.group_a_id else "b"


def _check_command(command: list[str]) -> None:
    if not command or len(command) > MAX_COMMAND_ARGS or any(
            not isinstance(c, str) or not c or len(c) > MAX_ARG_LEN or "\x00" in c for c in command):
        raise BadRequest(f"command: 1..{MAX_COMMAND_ARGS} non-empty strings")


def command_sha(command: list[str]) -> str:
    return hashlib.sha256("\x00".join(command).encode()).hexdigest()


def _count(db: Session, s: GroundSession, *statuses: str) -> int:
    q = select(func.count()).select_from(GroundRun).where(GroundRun.session_id == s.id)
    return db.execute(q.where(GroundRun.status.in_(statuses)) if statuses else q).scalar_one()


def refuse_while_running(db: Session, s: GroundSession) -> None:
    if _count(db, s, *ACTIVE):
        raise Conflict("a program is running in this room; wait until it has finished")


def outdate_proposals(db: Session, s: GroundSession, user_id: str) -> None:
    """An approval is for a program AND the files it will see: when those change, nobody's approval stands."""
    rows = db.execute(select(GroundRun).where(GroundRun.session_id == s.id, GroundRun.status == "proposed")).scalars()
    for r in rows:
        r.status = "outdated"
        audit(db, s.id, user_id, "run_outdated", {"run_id": r.id})


# ---- propose and approve ----------------------------------------------------------------------------------------
def propose_run(db: Session, session_id: str, user_id: str, *, command: list[str] | None = None,
                program: str | None = None, args: list[str] | None = None, summary: str = "",
                timeout_s: int | None = None, output_files: list[str] | None = None) -> GroundRun:
    """Either Python source (`program`, which both groups can read) with `args`, or a `command` that is in the image or
    was brought as a file. `output_files` are the only files it may write; their names are agreed here, so a program
    cannot use names to tell something."""
    s = get_session(db, session_id)
    side = decider_side(db, s, user_id)
    refuse_if_paused(db, "execution")
    s = lock_session(db, s.id)
    require_open(s)
    runnable()
    if bool(program and program.strip()) == bool(command):
        raise BadRequest("give a program or a command")
    if program:
        if len(program.encode()) > MAX_PROGRAM_BYTES or "\x00" in program:
            raise BadRequest(f"a program may be {MAX_PROGRAM_BYTES // 1000} KB of text")
        if args:
            _check_command(args)
        argv = ["python", "-I", "-c", program, *(args or [])]
    else:
        argv = list(command or [])
        _check_command(argv)
    cfg = ng_settings()
    if timeout_s is not None and not 1 <= timeout_s <= cfg.max_timeout_s:
        raise BadRequest(f"the time limit must be 1..{cfg.max_timeout_s} seconds")
    names = _output_names(output_files, cfg.max_output_files)
    check_text(summary, "description")
    if _count(db, s, "proposed") >= MAX_PROPOSED:
        raise Conflict("several programs already wait for approval; decide those first")
    if _count(db, s) >= MAX_RUNS:
        raise Conflict(f"this room has reached its limit of {MAX_RUNS} programs")
    r = GroundRun(session_id=s.id, requested_by=user_id, command=argv, program=program or None, summary=summary[:2000],
                  status="proposed", info={}, outputs=[], timeout_s=timeout_s or cfg.timeout_s, output_files=names,
                  approvals=add_decision(db, s, {}, side, user_id))
    db.add(r)
    db.flush()
    audit(db, s.id, user_id, "run_proposed", {"run_id": r.id, "command_sha256": command_sha(argv)}, side)
    if s.run_approval:
        notify_admins(db, [g for g in sides(s) if g != side], "neutralground.run_proposed",
                      "A program for Neutral Ground needs your approval", {"session_id": s.id, "run_id": r.id})
    else:
        _queue(db, s, r)
    return r


def _output_names(names: list[str] | None, limit: int) -> list[str] | None:
    if names is None:
        return None
    try:
        clean = sorted({safe_name(n) for n in names})
    except GroundError as exc:
        raise BadRequest(str(exc)) from exc
    if not 1 <= len(clean) <= limit:
        raise BadRequest(f"name 1..{limit} result files")
    return clean


def get_run(db: Session, run_id: str, user_id: str) -> tuple[GroundRun, GroundSession]:
    r = db.get(GroundRun, run_id)
    if r is None:
        raise NotFound("run not found")
    s = get_session(db, r.session_id)
    try:
        side_of(db, s, user_id)
    except NotFound as exc:
        raise NotFound("run not found") from exc
    return r, s


def _proposed(db: Session, run_id: str, user_id: str) -> tuple[GroundRun, GroundSession, str]:
    r, s = get_run(db, run_id, user_id)
    side = decider_side(db, s, user_id)
    s = lock_session(db, s.id)
    db.refresh(r)
    require_open(s)
    if r.status != "proposed":
        raise Conflict(f"run is {r.status}")
    return r, s, side


def approve_run(db: Session, run_id: str, user_id: str) -> GroundRun:
    refuse_if_paused(db, "execution")
    r, s, side = _proposed(db, run_id, user_id)
    r.approvals = add_decision(db, s, standing(db, s, r.approvals), side, user_id)
    audit(db, s.id, user_id, "run_approved", {"run_id": r.id}, side)
    if both_sides(s, r.approvals):
        _queue(db, s, r)
    db.flush()
    return r


def decline_run(db: Session, run_id: str, user_id: str) -> GroundRun:
    """The other group declines, or the proposing group takes it back."""
    r, s, side = _proposed(db, run_id, user_id)
    r.status = "withdrawn" if side in (r.approvals or {}) else "declined"
    audit(db, s.id, user_id, f"run_{r.status}", {"run_id": r.id}, side)
    notify_admins(db, sides(s), "neutralground.run_declined", "A program for Neutral Ground was declined or withdrawn",
                  {"session_id": s.id, "run_id": r.id}, skip={user_id})
    return r


def _queue(db: Session, s: GroundSession, r: GroundRun) -> None:
    refuse_while_running(db, s)
    r.status = "queued"
    db.flush()
    sideeffects.enqueue(db, RUN_KIND, {"run_id": r.id}, key=f"{RUN_KIND}:{r.id}")


# ---- run --------------------------------------------------------------------------------------------------------
def execute(db: Session, run_id: str) -> None:
    """Side effect, after the approval committed. `running` is committed before the program starts, so everyone sees it,
    no lock is held meanwhile (a wipe stops it at once) and a crash can never run it twice: the job marks it
    interrupted instead."""
    r = db.get(GroundRun, run_id)
    if r is None:
        return
    s = lock_session(db, r.session_id)
    db.refresh(r)
    if r.status != "queued":
        return
    if not is_open(s):
        r.status = "voided"
        return
    if s.run_approval and not both_sides(s, standing(db, s, r.approvals)):
        r.status, r.approvals = "proposed", standing(db, s, r.approvals)
        return
    if paused(db, "execution"):
        r.status, r.info = "error", {"note": "paused"}
        return
    items = db.execute(select(ManifestItem).where(ManifestItem.session_id == s.id,
                                                  ManifestItem.staged_at.is_not(None))).scalars().all()
    inputs: dict[str, list[str]] = {"a": [], "b": []}
    for it in items:
        inputs[slot_of(s, it.group_id)].append(it.sha256)
    schema = {"files": r.output_files, "max_total_bytes": ng_settings().out_tmpfs_mb * 1024 * 1024}
    ref, command, timeout = s.provider_ref or "", list(r.command), r.timeout_s
    r.status, r.started_at = "running", utcnow()
    sideeffects.checkpoint(db)
    try:
        res = runnable().run(ref, run_id, command, timeout, inputs=inputs, inputs_exact=True, output_schema=schema)
    except Exception as exc:  # noqa: BLE001 - a broken run is recorded, never retried by itself
        log.error("neutral ground run failed (%s)", type(exc).__name__)
        res = {"status": "error"}
    s = lock_session(db, s.id)
    db.refresh(r)
    if r.status == "running":
        _finish(db, s, r, res)
        if s.status == "open":
            notify_admins(db, sides(s), "neutralground.run_finished", _finished_title(r),
                          {"session_id": s.id, "run_id": r.id})


def _finished_title(r: GroundRun) -> str:
    return ("Results from Neutral Ground wait for your signature" if r.outputs
            else "A program on Neutral Ground has ended without results")


def _finish(db: Session, s: GroundSession, r: GroundRun, res: dict) -> None:
    r.status, r.exit_code, r.duration_ms = res["status"], res.get("exit_code"), res.get("duration_ms")
    r.info = {k: res[k] for k in ("image", "limits", "container") if k in res}
    if not is_open(s):  # wiped or expired while it ran: whatever came out is gone with the room
        r.status, r.info = "error", {"note": "room_closed"}
        res = {}
    outs = []
    for o in res.get("outputs", []):
        e = exports.add_export(db, s, r.requested_by, f"run-{r.id}/{o['name']}", o["sha256"],
                               r.summary or f"Output of Neutral Ground run {r.id}", run_id=r.id)
        outs.append({**o, "export_id": e.id})
    r.outputs = outs
    audit(db, s.id, r.requested_by, "run", {"run_id": r.id, "status": r.status, "outputs": len(outs),
                                            "command_sha256": command_sha(r.command)})
    db.flush()


def run_job(db: Session, session_id: str, user_id: str, command: list[str], summary: str = "",
            timeout_s: int | None = None) -> GroundRun:
    """For other modules (Score), at once and in the caller's transaction: their own two-sided agreement fixed what
    runs. Only in rooms such a module opened; everywhere else both groups approve (`propose_run`)."""
    s = get_session(db, session_id)
    decider_side(db, s, user_id)
    if not s.managed:  # a room opened without run approval is still no place for one side to use this path
        raise Forbidden("both groups must approve a program before it runs in this room")
    refuse_if_paused(db, "execution")
    require_open(s)
    _check_command(command)
    provider = runnable()
    r = GroundRun(session_id=s.id, requested_by=user_id, command=list(command), summary=summary[:2000],
                  status="running", info={}, outputs=[], timeout_s=timeout_s, approvals={})
    db.add(r)
    db.flush()
    # The job may see only material listed in the sealed manifests (checked by the ground before it runs).
    allowed: dict[str, list[str]] = {"a": [], "b": []}
    for it in db.execute(select(ManifestItem).where(ManifestItem.session_id == s.id)).scalars():
        allowed[slot_of(s, it.group_id)].append(it.sha256)
    try:
        res = provider.run(s.provider_ref or "", r.id, list(command), timeout_s, inputs=allowed, inputs_exact=False)
    except Exception as exc:  # noqa: BLE001 - a broken run is recorded, not a 500
        log.error("neutral ground run failed (%s)", type(exc).__name__)
        res = {"status": "error"}
    s = lock_session(db, s.id)
    _finish(db, s, r, res)
    if r.outputs:
        exports.ask_for_signatures(db, s, {"session_id": s.id, "run_id": r.id})
    return r


def list_runs(db: Session, session_id: str, limit: int | None = None, offset: int = 0) -> list[GroundRun]:
    q = select(GroundRun).where(GroundRun.session_id == session_id).order_by(GroundRun.created_at, GroundRun.id)
    return list(db.execute(q.offset(offset).limit(limit) if limit else q).scalars())
