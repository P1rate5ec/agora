"""Over My Shoulder: help request -> ranked waves of pings -> first to accept gets a private video room.

This file holds what people do to a request; see registry.py (helpers), waves.py (dispatch), session.py (the call)
and safety.py (blocks, bans, deletion).
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from agora.core.errors import Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import jitsi
from .models import HelpRequest
from .registry import MAX_ON_CALL_MINUTES, get_helper, remove_helper, set_on_call, upsert_helper  # noqa: F401
from .session import (  # noqa: F401
    acknowledge_camera,
    fallbacks,
    has_rated,
    rate,
    recording_allowed,
    report,
    session_for,
    set_recording_consent,
    to_secondopinion,
)
from .state import (  # noqa: F401
    NOTICES,
    OPEN_STATES,
    can_meet,
    close_pings,
    event,
    get_request,
    open_pings,
    party,
    ping_of,
    transition,
    withdraw,
)
from .waves import WAVE_MINUTES, advance, advance_due, create_request, send_wave  # noqa: F401

_TAKEN = "someone else already picked up, or the request closed"


def accept(db: Session, request_id: str, helper_id: str) -> HelpRequest:
    """First helper to accept wins; the database decides."""
    req = get_request(db, request_id)
    ping = ping_of(db, req, helper_id)
    if ping is None or not can_meet(db, req.requester_id, helper_id):
        raise NotFound("request not found")
    if ping.status != "pinged":
        raise Conflict(_TAKEN)
    jitsi.ensure_available()
    if not transition(db, req, {"state": "dispatching"},
                      {"state": "matched", "helper_id": helper_id, "matched_at": utcnow(), "next_wave_at": None,
                       "room_name": jitsi.new_room_name(), "recording_consent": {}, "camera_ack": {},
                       "helper_joined_at": None}):
        raise Conflict(_TAKEN)
    ping.status = "accepted"
    withdraw(db, helper_id, req.id)
    close_pings(db, req)
    notify(db, req.requester_id, "overmyshoulder.matched", "Someone is picking up",
           "Open the call and point your rear camera at the problem.", {"request_id": req.id, "priority": "high"})
    event(db, req, "matched", helper_id)
    return req


def decline(db: Session, request_id: str, helper_id: str) -> HelpRequest:
    req = get_request(db, request_id)
    ping = ping_of(db, req, helper_id)
    if ping is None:
        raise NotFound("request not found")
    if ping.status == "pinged":
        ping.status = "declined"
        withdraw(db, helper_id, req.id)
        db.flush()
        if req.state == "dispatching" and not open_pings(db, req.id):
            send_wave(db, req)
    return req


def complete(db: Session, request_id: str, user_id: str) -> HelpRequest:
    req = get_request(db, request_id)
    role = party(req, user_id)
    if req.state != "matched" or not transition(
            db, req, {"state": "matched", "helper_id": req.helper_id},
            {"state": "completed", "ended_at": utcnow(), "room_name": None}):
        raise Conflict("This help session is not open.")
    h = get_helper(db, req.helper_id or "")
    if h:
        h.sessions_count += 1
    other = req.helper_id if role == "requester" else req.requester_id
    notify(db, other or "", "overmyshoulder.completed", "Help session finished", "You can rate it now.",
           {"request_id": req.id})
    event(db, req, "completed", user_id)
    return req


def _redispatch(db: Session, req: HelpRequest, helper_id: str, ping_status: str) -> None:
    if not transition(db, req, {"state": "matched", "helper_id": helper_id},
                      {"state": "dispatching", "wave": 0, "helper_id": None, "room_name": None, "matched_at": None,
                       "recording_consent": {}, "camera_ack": {}, "helper_joined_at": None}):
        raise Conflict("This help session is not open.")
    ping = ping_of(db, req, helper_id)
    if ping:
        ping.status = ping_status
    db.flush()
    send_wave(db, req)


def no_show(db: Session, request_id: str, requester_id: str) -> HelpRequest:
    """The helper did not join: ask others. It counts against them only if they never opened the call."""
    req = get_request(db, request_id)
    if req.requester_id != requester_id:
        raise NotFound("request not found")
    if req.state != "matched":
        raise Conflict("no matched helper")
    helper_id, joined = req.helper_id or "", req.helper_joined_at is not None
    h = get_helper(db, helper_id)
    _redispatch(db, req, helper_id, "no_show")
    if h and not joined:
        h.no_show_count += 1
    notify(db, helper_id, "overmyshoulder.cancelled", "You are no longer on this help request",
           "The person asked others instead.", {"request_id": req.id})
    event(db, req, "no_show", requester_id)
    return req


def leave(db: Session, request_id: str, helper_id: str) -> HelpRequest:
    """The helper cannot help after all: the request goes back out to others."""
    req = get_request(db, request_id)
    if req.helper_id != helper_id:
        raise NotFound("request not found")
    requester = req.requester_id
    _redispatch(db, req, helper_id, "declined")
    notify(db, requester, "overmyshoulder.left", "Your helper cannot make it",
           "Looking for someone else." if req.state == "dispatching" else "Nobody else is free right now.",
           {"request_id": req.id})
    return req


def cancel(db: Session, request_id: str, requester_id: str) -> HelpRequest:
    req = get_request(db, request_id)
    if req.requester_id != requester_id:
        raise NotFound("request not found")
    helper_id = req.helper_id
    if not transition(db, req, {"state": OPEN_STATES}, {"state": "cancelled", "next_wave_at": None, "room_name": None}):
        raise Conflict("cannot cancel now")
    close_pings(db, req)
    if helper_id:
        notify(db, helper_id, "overmyshoulder.cancelled", "Help request cancelled", "No need to join.",
               {"request_id": req.id})
    event(db, req, "cancelled", requester_id)
    return req
