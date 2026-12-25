from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human
from agora.core.db import get_db
from agora.core.errors import BadRequest, Conflict
from agora.core.groups import groups_of
from agora.fieldlimits import ID
from agora.modules.tripwire.api import exports_open

from . import exports, files, runs, service, views
from .common import get_session as load_session
from .common import is_invited, side_of, sides_of
from .config import ng_settings
from .models import AuditEntry, GroundRun, GroundSession

router = APIRouter(prefix="/neutralground", tags=["neutralground"])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_human)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


class OpenIn(BaseModel):
    group_a_id: str = Field(max_length=ID)
    group_b_id: str | None = Field(default=None, max_length=ID)
    invite_user_id: str | None = Field(default=None, max_length=ID)
    purpose: str = Field(default="", max_length=2000)
    meta: dict = Field(default_factory=dict)
    ttl_days: int = Field(default=30, ge=1, le=30)
    run_approval: bool = True


class AcceptIn(BaseModel):
    group_id: str | None = Field(default=None, max_length=ID)


class Item(BaseModel):
    name: str = Field(max_length=256)
    sha256: str = Field(min_length=64, max_length=64)
    name_shared: bool = False


class ManifestIn(BaseModel):
    group_id: str = Field(max_length=ID)
    items: list[Item] = Field(min_length=1, max_length=200)


class ExportIn(BaseModel):
    artifact_name: str = Field(max_length=256)
    sha256: str = Field(min_length=64, max_length=64)
    summary: str = Field(default="", max_length=4000)


Arg = Annotated[str, Field(max_length=runs.MAX_ARG_LEN)]


class RunIn(BaseModel):
    """`program` (Python source both groups can read) with `args`, or a `command`."""

    command: list[Arg] = Field(default_factory=list, max_length=64)
    program: str | None = Field(default=None, max_length=runs.MAX_PROGRAM_BYTES)
    args: list[Arg] = Field(default_factory=list, max_length=60)
    summary: str = Field(default="", max_length=2000)
    timeout_s: int | None = Field(default=None, ge=1, le=86400)
    output_files: list[Annotated[str, Field(max_length=256)]] | None = Field(default=None, max_length=50)


def _view(db: Session, s: GroundSession, user_id: str) -> dict:
    if not is_invited(s, user_id):
        side_of(db, s, user_id)
    return views.session_views(db, [s], user_id)[0]


def _own_room(db: Session, session_id: str, user_id: str) -> None:
    """Rooms that another module opened (Score) are driven there: its agreement decides what enters, runs and leaves,
    and signing here would go around its checks. Reading, cancelling and wiping stay possible here."""
    s = load_session(db, session_id)
    side_of(db, s, user_id)
    if s.managed:
        raise Conflict("another part of Agora opened this room for both groups; continue there")


@router.post("/sessions")
def open_session(body: OpenIn, db: DB, me: Human) -> dict:
    s = service.open_session(db, body.group_a_id, body.group_b_id or "", me.user_id, body.purpose, body.meta,
                             body.ttl_days, invite_user_id=body.invite_user_id, run_approval=body.run_approval)
    return _view(db, s, me.user_id)


@router.get("/sessions")
def my_sessions(db: DB, me: Me, limit: Limit = 50, offset: Offset = 0) -> list[dict]:
    """Newest first: sessions of my groups, and proposals addressed to me."""
    gids = [g.id for g in groups_of(db, me.user_id)]
    rows = db.execute(select(GroundSession).where(
        (GroundSession.group_a_id.in_(gids)) | (GroundSession.group_b_id.in_(gids))
        | ((GroundSession.invited_user_id == me.user_id) & (GroundSession.status == "proposed")))
        .order_by(GroundSession.created_at.desc(), GroundSession.id).offset(offset).limit(limit)).scalars().all()
    return views.session_views(db, list(rows), me.user_id)


@router.get("/sessions/{session_id}")
def get_session(session_id: str, db: DB, me: Me) -> dict:
    s = load_session(db, session_id)
    if not is_invited(s, me.user_id):
        side_of(db, s, me.user_id)
        if s.status == "open":
            service.expire_if_due(db, s)
    return _view(db, s, me.user_id)


@router.post("/sessions/{session_id}/accept")
def accept(session_id: str, db: DB, me: Human, body: AcceptIn | None = None) -> dict:
    if not is_invited(load_session(db, session_id), me.user_id):
        _own_room(db, session_id, me.user_id)
    s = service.accept_session(db, session_id, me.user_id, body.group_id if body else None)
    return _view(db, s, me.user_id)


@router.post("/sessions/{session_id}/cancel")
def cancel(session_id: str, db: DB, me: Human) -> dict:
    s = service.cancel_session(db, session_id, me.user_id)
    if not sides_of(db, s, me.user_id):  # an invited person who declined sees nothing more of it
        return {"session_id": s.id, "status": s.status}
    return _view(db, s, me.user_id)


@router.post("/sessions/{session_id}/manifest")
def manifest(session_id: str, body: ManifestIn, db: DB, me: Me) -> dict:
    _own_room(db, session_id, me.user_id)
    files.submit_manifest(db, session_id, body.group_id, me.user_id, [i.model_dump() for i in body.items])
    return _view(db, load_session(db, session_id), me.user_id)


@router.delete("/sessions/{session_id}/manifest/{item_id}")
def remove_file(session_id: str, item_id: str, db: DB, me: Me) -> dict:
    _own_room(db, session_id, me.user_id)
    return _view(db, files.remove_item(db, session_id, item_id, me.user_id), me.user_id)


@router.post("/sessions/{session_id}/exports", dependencies=[Depends(exports_open)])
def request_export(session_id: str, body: ExportIn, db: DB, me: Me) -> dict:
    _own_room(db, session_id, me.user_id)
    e = exports.request_export(db, session_id, me.user_id, body.artifact_name, body.sha256, body.summary)
    return views.export_dict(db, e, me.user_id)


@router.post("/exports/{export_id}/sign", dependencies=[Depends(exports_open)])
def sign(export_id: str, db: DB, me: Human) -> dict:
    _own_room(db, exports.get_export(db, export_id, me.user_id)[1].id, me.user_id)
    return views.export_dict(db, exports.sign_export(db, export_id, me.user_id), me.user_id)


@router.post("/exports/{export_id}/decline", dependencies=[Depends(exports_open)])
def decline_export(export_id: str, db: DB, me: Human) -> dict:
    _own_room(db, exports.get_export(db, export_id, me.user_id)[1].id, me.user_id)
    return views.export_dict(db, exports.decline_export(db, export_id, me.user_id), me.user_id)


@router.get("/exports/{export_id}", dependencies=[Depends(exports_open)])
def get_export(export_id: str, db: DB, me: Me) -> dict:
    return views.export_dict(db, exports.get_export(db, export_id, me.user_id)[0], me.user_id)


@router.post("/sessions/{session_id}/wipe")
def wipe(session_id: str, db: DB, me: Human) -> dict:
    return _view(db, service.wipe(db, session_id, me.user_id), me.user_id)


@router.get("/sessions/{session_id}/audit")
def audit(session_id: str, db: DB, me: Me, limit: Annotated[int, Query(ge=1, le=500)] = 200, offset: Offset = 0,
          newest_first: bool = False) -> list[dict]:
    s = load_session(db, session_id)
    side_of(db, s, me.user_id)
    order = ((AuditEntry.created_at.desc(), AuditEntry.id.desc()) if newest_first
             else (AuditEntry.created_at, AuditEntry.id))
    rows = db.execute(select(AuditEntry).where(AuditEntry.session_id == s.id).order_by(*order)
                      .offset(offset).limit(limit)).scalars().all()
    return views.audit_views(list(rows), sides_of(db, s, me.user_id))


async def _body(request: Request, cap: int) -> bytes:
    """The raw body, never more than `cap` bytes of it in memory (also when no length was announced)."""
    parts, total = [], 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > cap:
            raise BadRequest("input too large")
        parts.append(chunk)
    return b"".join(parts)


@router.post("/sessions/{session_id}/inputs")
async def stage_input(session_id: str, request: Request, db: DB, me: Me,
                      group_id: str = Query(..., max_length=ID), name: str = Query(..., max_length=256)) -> dict:
    """Raw request body = the file's bytes (application/octet-stream)."""
    await run_in_threadpool(_own_room, db, session_id, me.user_id)
    await run_in_threadpool(files.check_upload, db, session_id, group_id, me.user_id)
    data = await _body(request, ng_settings().max_input_mb * 1024 * 1024)
    return await run_in_threadpool(files.stage_input, db, session_id, group_id, me.user_id, name, data)


@router.post("/sessions/{session_id}/runs")
def propose_run(session_id: str, body: RunIn, db: DB, me: Human) -> dict:
    """Propose a program. It runs once an admin of the other group approved it (at once when the session was agreed
    without approvals); follow it with `GET .../runs`."""
    _own_room(db, session_id, me.user_id)
    return _run_view(db, runs.propose_run(
        db, session_id, me.user_id, command=body.command, program=body.program, args=body.args, summary=body.summary,
        timeout_s=body.timeout_s, output_files=body.output_files), me.user_id)


def _run_view(db: Session, r: GroundRun, user_id: str) -> dict:
    return views.run_views(db, [r], sides_of(db, load_session(db, r.session_id), user_id))[0]


@router.post("/runs/{run_id}/approve")
def approve_run(run_id: str, db: DB, me: Human) -> dict:
    _own_room(db, runs.get_run(db, run_id, me.user_id)[1].id, me.user_id)
    return _run_view(db, runs.approve_run(db, run_id, me.user_id), me.user_id)


@router.post("/runs/{run_id}/decline")
def decline_run(run_id: str, db: DB, me: Human) -> dict:
    _own_room(db, runs.get_run(db, run_id, me.user_id)[1].id, me.user_id)
    return _run_view(db, runs.decline_run(db, run_id, me.user_id), me.user_id)


@router.get("/sessions/{session_id}/runs")
def list_runs(session_id: str, db: DB, me: Me, limit: Limit = 200, offset: Offset = 0) -> list[dict]:
    s = load_session(db, session_id)
    side_of(db, s, me.user_id)
    return views.run_views(db, runs.list_runs(db, s.id, limit, offset), sides_of(db, s, me.user_id))


@router.get("/exports/{export_id}/content", dependencies=[Depends(exports_open)])
def export_content(export_id: str, db: DB, me: Me) -> Response:
    _own_room(db, exports.get_export(db, export_id, me.user_id)[1].id, me.user_id)
    name, data = exports.released_output(db, export_id, me.user_id)
    safe = name.replace("/", "_").replace('"', "")
    return Response(content=data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{safe}"', "Cache-Control": "no-store"})
