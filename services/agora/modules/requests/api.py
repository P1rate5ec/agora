"""Functions other modules may call."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from . import service


def are_connected(db: Session, a: str, b: str) -> bool:
    return service.are_connected(db, a, b)


def connections_of(db: Session, user_id: str) -> list[str]:
    return service.connections_of(db, user_id)


def has_pending(db: Session, a: str, b: str) -> bool:
    return service.has_pending(db, a, b)


def pending_with(db: Session, user_id: str) -> set[str]:
    """Everyone with an open connect request to or from `user_id` (one query; batch of `has_pending`)."""
    return service.pending_with(db, user_id)


def list_requests(db: Session, user_id: str, direction: str) -> list[dict]:
    """The member's open connect requests, newest first; direction "incoming" (their inbox only: what was filtered away
    stays filtered) or "outgoing": [{id, from_user_id, to_user_id, note, created_at}]."""
    return [{"id": r.id, "from_user_id": r.from_user_id, "to_user_id": r.to_user_id, "note": r.note, "created_at": r.created_at.isoformat()}
            for r in service.list_requests(db, user_id, direction == "incoming")]


def export_user_data(db: Session, user_id: str) -> dict:
    return service.export_user_data(db, user_id)


def create_request(db: Session, from_id: str, to_id: str, note: str = "", proposed_time=None):
    """Create a connect request on behalf of a human. Callers (agents approvals) must have the human's approval;
    all the usual checks (block, duplicates, caps, note moderation) apply. Returns the request id."""
    return service.create_request(db, from_id, to_id, note, proposed_time).id


def accept_request(db: Session, request_id: str, user_id: str) -> str:
    """Accept as the recipient (human-approved). Opens the DM; returns the interview id."""
    _req, iv = service.accept(db, request_id, user_id)
    return iv.id


def reconcile_intro_dms(db: Session) -> int:
    """Nightly reconciliation (reconcile module): re-queue intro DMs that never opened. Returns rows queued."""
    from . import intro

    return intro.reconcile_intro_dms(db)


def request_times(db: Session) -> dict[str, list[tuple[str, datetime]]]:
    """(member id, when) lists, for the anonymous launch totals (staffaudit/launch.py): `sent` (a connect request
    sent), `accepted` (a request they sent was accepted) and `answered` (they accepted or declined one). Never the
    other person or the note."""
    from sqlalchemy import select

    from .models import ConnectRequest as R

    rows = db.execute(select(R.from_user_id, R.to_user_id, R.status, R.created_at, R.responded_at)).all()
    done = [r for r in rows if r.responded_at is not None and r.status in ("accepted", "declined")]
    return {"sent": [(r.from_user_id, r.created_at) for r in rows],
            "accepted": [(r.from_user_id, r.responded_at) for r in done if r.status == "accepted"],
            "answered": [(r.to_user_id, r.responded_at) for r in done]}
