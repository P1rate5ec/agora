"""A member asks for a copy of their own files. Agora cannot read the server, so an admin runs `agora-export` there and
marks the request done; the member then downloads the file, encrypted to their own key."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import Conflict, NotFound
from agora.core.notify import notify

from . import states
from .models import ExportRequest, Workspace

MAX_SHOWN = 100


def request_export(db: Session, ws: Workspace, user_id: str) -> ExportRequest:
    """One open request per member: asking again returns the one that is waiting."""
    groups.require_member(db, ws.group_id, user_id)
    if ws.state in (*states.FINISHED_STATES, "ending"):
        raise Conflict("this workspace has ended")
    states.lock(db, ws)
    open_req = db.scalars(select(ExportRequest).where(ExportRequest.workspace_id == ws.id,
                                                      ExportRequest.user_id == user_id,
                                                      ExportRequest.status == "requested")).first()
    if open_req is not None:
        return open_req
    req = ExportRequest(workspace_id=ws.id, user_id=user_id, status="requested")
    db.add(req)
    db.flush()
    states.audit(db, ws, "export_requested", user_id, {"export_request_id": req.id})
    states.notify_admins(db, ws, "workspaces.export_requested", "A member asked for a copy of their files",
                         "Run `agora-export` on the workspace server, or help them download their files. "
                         "Then mark the request as done.", skip=user_id)
    return req


def view(e: ExportRequest) -> dict:
    return {"id": e.id, "user_id": e.user_id, "status": e.status, "created_at": states.aware(e.created_at).isoformat()}


def list_for(db: Session, ws: Workspace, user_id: str) -> list[dict]:
    """The caller's own requests; an admin sees every open one too."""
    admin = groups.require_member(db, ws.group_id, user_id).role == "admin"
    q = select(ExportRequest).where(ExportRequest.workspace_id == ws.id)
    if admin:
        q = q.where((ExportRequest.user_id == user_id) | (ExportRequest.status == "requested"))
    else:
        q = q.where(ExportRequest.user_id == user_id)
    return [view(e) for e in db.scalars(q.order_by(ExportRequest.created_at.desc()).limit(MAX_SHOWN))]


def _get(db: Session, ws: Workspace, request_id: str) -> ExportRequest:
    e = db.get(ExportRequest, request_id)
    if e is None or e.workspace_id != ws.id:
        raise NotFound("export request not found")
    return e


def finish(db: Session, ws: Workspace, request_id: str, admin_id: str) -> dict:
    groups.require_group_admin(db, ws.group_id, admin_id)
    e = _get(db, ws, request_id)
    if e.status != "requested":
        raise Conflict("this request is already closed")
    e.status = "done"
    states.audit(db, ws, "export_done", admin_id, {"export_request_id": e.id})
    if e.user_id != admin_id:
        notify(db, e.user_id, "workspaces.export_done", "The copy of your files is ready",
               "A group admin made it on the workspace server. Ask them for the link, and open it with your own key.",
               {"workspace_id": ws.id, "group_id": ws.group_id})
    db.flush()
    return view(e)


def cancel(db: Session, ws: Workspace, request_id: str, user_id: str) -> dict:
    e = _get(db, ws, request_id)
    if e.user_id != user_id:
        raise NotFound("export request not found")
    if e.status != "requested":
        raise Conflict("this request is already closed")
    e.status = "cancelled"
    db.flush()
    return view(e)
