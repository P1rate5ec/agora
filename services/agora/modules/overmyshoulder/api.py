"""Functions other modules may call (import lazily)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import service
from .models import HelpRequest, Ping, Rating
from .views import helper_view, request_view


def request_help(db: Session, requester_id: str, instrument: str, problem: str, urgency: str = "normal",
                 languages: list[str] | None = None) -> dict[str, Any]:
    """Open a bench-help request and ping the first wave of helpers."""
    return request_view(service.create_request(db, requester_id, instrument, problem, urgency, languages))


def status(db: Session, request_id: str) -> dict[str, Any]:
    """No permission check: callers pass only requests their user owns."""
    req = service.get_request(db, request_id)
    service.advance(db, req)
    return request_view(req)


def advance_due(db: Session, now: datetime | None = None) -> int:
    """Worker hook: send due waves and close sessions left open too long."""
    return service.advance_due(db, now)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    h = service.get_helper(db, user_id)
    reqs = db.execute(select(HelpRequest).where(or_(HelpRequest.requester_id == user_id, HelpRequest.helper_id == user_id))).scalars()
    pings = db.execute(select(Ping).where(Ping.helper_id == user_id)).scalars()
    ratings = db.execute(select(Rating).where(or_(Rating.rater_id == user_id, Rating.ratee_id == user_id))).scalars()
    return {
        "helper_profile": helper_view(h) if h else None,
        "requests": [request_view(r, user_id) for r in reqs],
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
    for rt in db.execute(select(Rating).where(Rating.rater_id == user_id)).scalars():
        rt.note = ""
    db.flush()


# Picked up by agora.worker: next waves and stale sessions.
PERIODIC_JOBS = [("overmyshoulder.advance_due", advance_due, 30)]
