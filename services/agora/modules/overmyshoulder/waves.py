"""Dispatch: a new request, ranked waves of pings, giving up, and expiring sessions nobody closed."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import dispatch, jitsi
from .models import HelpRequest, Ping
from .state import aware, close_pings, event, open_pings, ping_of, transition

WAVE_MINUTES = {"high": 2, "normal": 5, "low": 15}
MAX_WAVES = 4
REQUEST_LIMIT, REQUEST_WINDOW = 5, 3600
SESSION_HOURS = 4


def create_request(db: Session, requester_id: str, instrument: str, problem: str, urgency: str = "normal",
                   languages: list[str] | None = None) -> HelpRequest:
    if urgency not in WAVE_MINUTES:
        raise BadRequest("urgency must be low, normal or high")
    problem = " ".join((problem or "").split())
    instrument = " ".join((instrument or "").split())[:200]
    if not problem or len(problem) > 300 or not instrument:
        raise BadRequest("name the instrument and a one-line problem (max 300 characters)")
    jitsi.ensure_available()  # never ping people for a call that could not happen
    from agora.modules.moderation import api as mod

    ok, reasons = mod.check_text(f"{instrument} {problem}")
    if not ok:
        from agora.modules.moderation.api import plain_reasons

        raise BadRequest("text not allowed: " + plain_reasons(reasons))
    if not mod.allow_action(db, requester_id, "overmyshoulder.request", REQUEST_LIMIT, REQUEST_WINDOW):
        raise Conflict("too many help requests; try again later")
    req = HelpRequest(requester_id=requester_id, instrument=instrument, problem=problem, urgency=urgency,
                      instrument_tags=dispatch.tags_from(instrument),
                      languages=[lang.strip().lower() for lang in (languages or []) if lang.strip()][:5])
    db.add(req)
    db.flush()
    event(db, req, "requested", requester_id)
    send_wave(db, req)
    return req


def send_wave(db: Session, req: HelpRequest, now: datetime | None = None) -> int:
    """Ping the next few helpers. Pings from earlier waves stay open. Returns how many were added."""
    now = now or utcnow()
    if req.state != "dispatching":
        return 0
    wave = req.wave
    picks = dispatch.rank_helpers(db, req, now) if wave < MAX_WAVES else []
    if not picks and (wave >= MAX_WAVES or not open_pings(db, req.id)):
        _give_up(db, req)
        return 0
    # Claim the wave first: two workers (or a worker and a page load) never send it twice.
    if not transition(db, req, {"state": "dispatching", "wave": wave},
                      {"wave": wave + 1, "next_wave_at": now + timedelta(minutes=WAVE_MINUTES[req.urgency])}):
        return 0
    for c in picks:
        again = ping_of(db, req, c["user_id"])
        if again:
            again.status, again.wave = "pinged", req.wave
        else:
            db.add(Ping(request_id=req.id, helper_id=c["user_id"], wave=req.wave))
        notify(db, c["user_id"], "overmyshoulder.ping", f"Bench help needed: {req.instrument}", req.problem,
               {"request_id": req.id, "priority": "high", "urgency": req.urgency})
    db.flush()
    return len(picks)


def _give_up(db: Session, req: HelpRequest) -> None:
    if not transition(db, req, {"state": "dispatching"}, {"state": "unanswered", "next_wave_at": None}):
        return
    close_pings(db, req)
    notify(db, req.requester_id, "overmyshoulder.unanswered", "Nobody free knows this instrument right now",
           "You can ask again later, or ask for a written second opinion.", {"request_id": req.id})
    event(db, req, "unanswered", None)


def advance(db: Session, req: HelpRequest, now: datetime | None = None) -> HelpRequest:
    now = now or utcnow()
    due = aware(req.next_wave_at)
    if req.state == "dispatching" and due and now >= due:
        send_wave(db, req, now)
    return req


def expire_sessions(db: Session, now: datetime | None = None) -> int:
    """A session nobody marked as done is closed after SESSION_HOURS, so its call link stops being given out."""
    now = now or utcnow()
    rows = db.execute(select(HelpRequest).where(HelpRequest.state == "matched",
                                                HelpRequest.matched_at <= now - timedelta(hours=SESSION_HOURS))).scalars().all()
    n = 0
    for req in rows:
        if transition(db, req, {"state": "matched", "helper_id": req.helper_id},
                      {"state": "completed", "ended_at": now, "room_name": None}):
            event(db, req, "completed", None)
            n += 1
    return n


def advance_due(db: Session, now: datetime | None = None) -> int:
    """Worker: send due waves and close stale sessions. Returns how many requests changed."""
    now = now or utcnow()
    rows = db.execute(select(HelpRequest).where(HelpRequest.state == "dispatching")).scalars().all()
    n = 0
    for req in rows:
        due = aware(req.next_wave_at)
        if due and now >= due:
            send_wave(db, req, now)
            n += 1
    return n + expire_sessions(db, now)
