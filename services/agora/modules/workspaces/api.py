"""Functions other modules may call."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from . import lifecycle, people, service
from .models import (
    ExportRequest,
    MeshDevice,
    Sponsorship,
    UsageReport,
    Workspace,
    WorkspaceEvent,
    WorkspaceKey,
)


def workspace_for_group(db: Session, group_id: str) -> dict | None:
    """The group's live (not ended) workspace as a dict, or None. Caller checks membership."""
    ws = service.live_workspace_for_group(db, group_id)
    return service.workspace_dict(db, ws) if ws else None


def tick(db: Session, now: datetime | None = None) -> int:
    """Billing + lifecycle job; call from the scheduler (e.g. hourly)."""
    return lifecycle.tick(db, now)


def finish_ended(db: Session, now: datetime | None = None) -> int:
    """Job, also while the module is off: finish wipes a group asked for and cut off revoked devices."""
    return lifecycle.finish_ended(db, now)


PERIODIC_JOBS = [("workspaces.finish_ended", finish_ended, 300)]


def export_user_data(db: Session, user_id: str) -> dict:
    """What Agora holds about this user for workspaces (never workspace contents: Agora cannot read them)."""
    def rows(q: Select) -> list:
        return list(db.scalars(q))

    devices = rows(select(MeshDevice).where(MeshDevice.user_id == user_id))
    splits = db.execute(select(Workspace.id, Workspace.billing_split)).all()
    return {
        "public_keys": [{"workspace_id": k.workspace_id, "fingerprint": k.fingerprint,
                         "age_recipient": k.age_recipient}
                        for k in rows(select(WorkspaceKey).where(WorkspaceKey.user_id == user_id))],
        "devices": [{"workspace_id": d.workspace_id, "label": d.label, "node_name": d.node_name, "state": d.state,
                     "created_at": d.created_at.isoformat()} for d in devices],
        "sponsorships": [{"workspace_id": s.workspace_id,
                          "role": "sponsor" if s.sponsor_user_id == user_id else "beneficiary",
                          "max_monthly_minor": s.max_monthly_minor, "active": s.active,
                          "created_at": s.created_at.isoformat()}
                         for s in rows(select(Sponsorship).where(or_(Sponsorship.sponsor_user_id == user_id,
                                                                     Sponsorship.beneficiary_user_id == user_id)))],
        "usage": [{"workspace_id": u.workspace_id, "period": u.period, "units": u.units}
                  for u in rows(select(UsageReport).where(UsageReport.user_id == user_id))],
        "cost_shares": [{"workspace_id": w, "mode": sp["mode"], "weight": (sp.get("shares") or {}).get(user_id)}
                        for w, sp in splits if sp and (sp.get("payer_id") == user_id
                                                          or user_id in (sp.get("shares") or {}))],
        "export_requests": [{"workspace_id": e.workspace_id, "status": e.status,
                             "created_at": e.created_at.isoformat()}
                            for e in rows(select(ExportRequest).where(ExportRequest.user_id == user_id))],
        "actions": [{"workspace_id": e.workspace_id, "action": e.action, "at": e.created_at.isoformat()}
                    for e in rows(select(WorkspaceEvent).where(WorkspaceEvent.actor_id == user_id))],
        "note": "Workspace files live on the group's own server; export them there.",
    }


def delete_user_data(db: Session, user_id: str) -> None:
    """Account deletion: devices cut off, keys, requests, usage, sponsorships and codes deleted, and the person's id
    taken out of the group's audit trail (also runs on `user.deleted`; idempotent)."""
    people.erase(db, user_id)


# ---- workspace object storage (see storage.py) ----------------------------------------------------------------
# Raises LookupError when the group has no live workspace (or the workspace is another group's), and
# `storage.StorageError` (a RuntimeError) / `storage.QuotaExceeded` for storage failures.

def _group_ws(db: Session, group_id: str, workspace_id: str | None = None) -> str:
    if workspace_id is None:
        ws = service.live_workspace_for_group(db, group_id)
    else:
        ws = db.get(Workspace, workspace_id)
    if ws is None or ws.group_id != group_id or ws.state not in lifecycle.LIVE_STATES or ws.state == "ending":
        raise LookupError("group has no live workspace storage")
    return ws.id


def storage_put(db: Session, group_id: str, key: str, data: bytes,
                content_type: str = "application/octet-stream") -> dict:
    """Store bytes in the group's live workspace bucket. Returns {workspace_id, bucket, key, size, etag}."""
    from .storage import get_storage

    wid = _group_ws(db, group_id)
    return {"workspace_id": wid, **get_storage().put(wid, key, data, content_type)}


def storage_get(db: Session, group_id: str, workspace_id: str, key: str) -> bytes:
    from .storage import get_storage

    return get_storage().get(_group_ws(db, group_id, workspace_id), key)


def storage_delete(db: Session, group_id: str, workspace_id: str, key: str) -> None:
    from .storage import get_storage

    get_storage().delete(_group_ws(db, group_id, workspace_id), key)


def on_late_side_effect(db: Session, kind: str, payload: dict) -> None:
    """A server asked for before workspaces were switched off for a long time is not rented on its own any more: an
    admin presses "try again", which uses the period already paid (core/release_resume.py)."""
    from . import provision

    ws = db.get(Workspace, str(payload.get("workspace_id", ""))) if kind == provision.CREATE_EFFECT else None
    # With `create_attempted_at` set the provider was asked already and a server may exist: the tick looks for that one.
    if ws is not None and ws.state == "provisioning" and not ws.instance_id and ws.create_attempted_at is None:
        provision._failed(db, ws, "paused")
