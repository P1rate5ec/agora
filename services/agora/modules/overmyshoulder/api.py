"""Functions other modules may call (import lazily)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from . import service
from .models import HelpRequest, Ping, Rating
from .views import helper_view as _helper_view  # "_" = not gated: export, deletion
from .views import request_view as _request_view

KEEP_DAYS = 90


def request_help(db: Session, requester_id: str, instrument: str, problem: str, urgency: str = "normal",
                 languages: list[str] | None = None) -> dict[str, Any]:
    """Open a bench-help request and ping the first wave of helpers."""
    return _request_view(service.create_request(db, requester_id, instrument, problem, urgency, languages))


def status(db: Session, request_id: str) -> dict[str, Any]:
    """No permission check: callers pass only requests their user owns."""
    req = service.get_request(db, request_id)
    service.advance(db, req)
    return _request_view(req)


def advance_due(db: Session, now: datetime | None = None) -> int:
    """Worker hook: send due waves and close sessions left open too long."""
    return service.advance_due(db, now)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    h = service.get_helper(db, user_id)
    reqs = db.execute(select(HelpRequest).where(or_(HelpRequest.requester_id == user_id, HelpRequest.helper_id == user_id))).scalars()
    pings = db.execute(select(Ping).where(Ping.helper_id == user_id)).scalars()
    ratings = db.execute(select(Rating).where(or_(Rating.rater_id == user_id, Rating.ratee_id == user_id))).scalars()
    return {
        "helper_profile": _helper_view(h) if h else None,
        "requests": [_request_view(r, user_id) for r in reqs],
        "pings": [{"request_id": p.request_id, "wave": p.wave, "status": p.status} for p in pings],
        "ratings": [{"request_id": r.request_id, "given": r.rater_id == user_id, "stars": r.stars,
                     "note": r.note if r.rater_id == user_id else ""} for r in ratings],
    }


def delete_user_data(db: Session, user_id: str) -> None:
    from .safety import stop_user

    stop_user(db, user_id)
    service.remove_helper(db, user_id)
    for r in db.execute(select(HelpRequest).where(HelpRequest.requester_id == user_id)).scalars():
        for p in db.execute(select(Ping).where(Ping.request_id == r.id)).scalars():
            service.withdraw(db, p.helper_id, r.id)
        r.problem, r.instrument, r.instrument_tags, r.room_name = "[deleted]", "[deleted]", [], None
    for p in db.execute(select(Ping).where(Ping.helper_id == user_id)).scalars():
        db.delete(p)
    for rt in db.execute(select(Rating).where(or_(Rating.rater_id == user_id, Rating.ratee_id == user_id))).scalars():
        if rt.rater_id == user_id:
            rt.note, rt.rater_id = "", _nobody(rt.id)
        else:
            rt.ratee_id = _nobody(rt.id)
    for r in db.execute(select(HelpRequest).where(or_(HelpRequest.requester_id == user_id, HelpRequest.helper_id == user_id))).scalars():
        if r.requester_id == user_id:
            r.requester_id = _nobody(r.id)
        if r.helper_id == user_id:
            r.helper_id = _nobody(r.id)
        r.recording_consent = {k: v for k, v in (r.recording_consent or {}).items() if k != user_id}
        r.camera_ack = {k: v for k, v in (r.camera_ack or {}).items() if k != user_id}
    db.flush()


def _nobody(row_id: str) -> str:
    """Stands where a deleted member's id was: says that someone was there, never who."""
    return f"erased:{row_id}"[:64]


def purge_expired(db: Session, now: datetime | None = None) -> int:
    """Daily job `overmyshoulder.purge_expired` (runs even while the module is off): finished requests go after
    KEEP_DAYS with their pings and ratings. A helper's totals live on the helper row and stay."""
    cut = (now or datetime.now(UTC)) - timedelta(days=KEEP_DAYS)
    ids = list(db.scalars(select(HelpRequest.id).where(HelpRequest.state.in_(("completed", "unanswered", "cancelled")),
                                                       HelpRequest.updated_at < cut).limit(1000)))
    if ids:
        for model, col in ((Ping, Ping.request_id), (Rating, Rating.request_id), (HelpRequest, HelpRequest.id)):
            db.execute(delete(model).where(col.in_(ids)).execution_options(synchronize_session=False))
        db.flush()
    return len(ids)


# Picked up by agora.worker: next waves and stale sessions; old requests once a day.
PERIODIC_JOBS = [("overmyshoulder.advance_due", advance_due, 30), ("overmyshoulder.purge_expired", purge_expired, 86400)]
