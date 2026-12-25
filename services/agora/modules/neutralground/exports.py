"""The exit gate: nothing leaves a room until an admin of EACH group has signed it (2-of-2)."""
from __future__ import annotations

import hashlib

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from .common import (
    HEX64,
    add_decision,
    audit,
    both_sides,
    check_text,
    decider_side,
    get_session,
    lock_session,
    notify_admins,
    require_open,
    seal_hash,
    side_of,
    sides,
    standing,
)
from .guards import refuse_if_paused
from .models import ExportRequest, GroundRun, GroundSession

MAX_PENDING = 100


def get_export(db: Session, export_id: str, user_id: str) -> tuple[ExportRequest, GroundSession]:
    """404 with the same text for a missing export and for someone else's."""
    e = db.get(ExportRequest, export_id)
    if e is None:
        raise NotFound("export not found")
    s = get_session(db, e.session_id)
    try:
        side_of(db, s, user_id)
    except NotFound as exc:
        raise NotFound("export not found") from exc
    return e, s


def request_export(db: Session, session_id: str, requested_by: str, artifact_name: str, sha256: str,
                   summary: str) -> ExportRequest:
    """Both groups are asked to sign a file by its fingerprint. Agora does not hold the file."""
    s = get_session(db, session_id)
    side = side_of(db, s, requested_by)
    s = lock_session(db, s.id)
    require_open(s)
    sha, name = sha256.lower(), artifact_name.strip()[:256]
    if not HEX64.fullmatch(sha) or not name:
        raise BadRequest("artifact_name and a 64-hex sha256 are required")
    check_text(f"{name} {summary}", "request")
    waiting = db.execute(select(func.count()).select_from(ExportRequest).where(
        ExportRequest.session_id == s.id, ExportRequest.status == "pending")).scalar_one()
    if waiting >= MAX_PENDING:
        raise Conflict("too many requests wait for signatures; decide those first")
    e = add_export(db, s, requested_by, name, sha, summary)
    audit(db, s.id, requested_by, "export_requested", {"export_id": e.id, "sha256": sha}, side)
    ask_for_signatures(db, s, {"session_id": s.id, "export_id": e.id})
    return e


def add_export(db: Session, s: GroundSession, requested_by: str, name: str, sha: str, summary: str,
               run_id: str | None = None) -> ExportRequest:
    e = ExportRequest(session_id=s.id, requested_by=requested_by, artifact_name=name[:256], sha256=sha,
                      summary=summary[:4000], signatures={}, run_id=run_id)
    db.add(e)
    db.flush()
    return e


def ask_for_signatures(db: Session, s: GroundSession, data: dict) -> None:
    notify_admins(db, sides(s), "neutralground.export_requested",
                  "An export from Neutral Ground needs your signature", data)


def _pending(db: Session, export_id: str, user_id: str) -> tuple[ExportRequest, GroundSession, str]:
    e, s = get_export(db, export_id, user_id)
    side = decider_side(db, s, user_id)
    refuse_if_paused(db, "exports")
    s = lock_session(db, s.id)
    db.refresh(e)
    require_open(s)
    if e.status != "pending":
        raise Conflict(f"export is {e.status}")
    return e, s, side


def sign_export(db: Session, export_id: str, user_id: str) -> ExportRequest:
    e, s, side = _pending(db, export_id, user_id)
    held = standing(db, s, e.signatures)  # a signer who is no longer an admin does not count any more
    lapsed = sorted(set(e.signatures or {}) - set(held))
    e.signatures = add_decision(db, s, held, side, user_id)
    for gid in lapsed:
        audit(db, s.id, "system", "signature_lapsed", {"export_id": e.id, "group_id": gid})
    audit(db, s.id, user_id, "export_signed", {"export_id": e.id, "group_id": side}, side)
    if both_sides(s, e.signatures):
        e.status, e.released_at = "released", utcnow()
        e.seal_id = seal_hash(db, user_id, e.sha256, "neutralground.export",
                              {"session_id": s.id, "export_id": e.id, "signed_by_groups": sorted(e.signatures)})
        audit(db, s.id, "system", "export_released", {"export_id": e.id, "seal_id": e.seal_id})
        events.publish(db, "neutralground.export_released",
                       {"session_id": s.id, "export_id": e.id, "sha256": e.sha256, "seal_id": e.seal_id})
        notify_admins(db, sides(s), "neutralground.export_released", "Both groups signed: a result may leave the room",
                      {"session_id": s.id, "export_id": e.id}, skip={user_id})
    db.flush()
    return e


def decline_export(db: Session, export_id: str, user_id: str) -> ExportRequest:
    """Either group says no (also after its own signature): the file stays in the room and goes with it."""
    e, s, side = _pending(db, export_id, user_id)
    e.status = "declined"
    audit(db, s.id, user_id, "export_declined", {"export_id": e.id, "group_id": side}, side)
    notify_admins(db, sides(s), "neutralground.export_declined", "An export from Neutral Ground was declined",
                  {"session_id": s.id, "export_id": e.id}, skip={user_id})
    return e


def released_output(db: Session, export_id: str, user_id: str) -> tuple[str, bytes]:
    """(name, bytes) of a run output, only once its export is released and while the ground still exists."""
    from . import runs

    e, s = get_export(db, export_id, user_id)
    side = side_of(db, s, user_id)
    if e.status != "released":
        raise Conflict("export is not released (both groups must sign)")
    refuse_if_paused(db, "exports")
    for r in db.execute(select(GroundRun).where(GroundRun.session_id == s.id)).scalars():
        for o in r.outputs or []:
            if o.get("export_id") == e.id:
                require_open(s)
                try:
                    data = runs.runnable().read_output(s.provider_ref or "", r.id, o["name"])
                except Exception as exc:
                    raise Conflict("the room did not hand out the file; try again") from exc
                if hashlib.sha256(data).hexdigest() != e.sha256:
                    raise Conflict("held output does not match the released hash")
                audit(db, s.id, user_id, "output_read", {"export_id": e.id}, side)
                return o["name"], data
    raise NotFound("this export is not a run output")
