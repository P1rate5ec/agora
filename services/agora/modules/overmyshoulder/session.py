"""The live session: camera notice, call link, recording consent, rating and thanks, reports, fallbacks."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.release_gate import FeatureUnavailable

from . import jitsi
from .models import HelpRequest, Rating
from .registry import get_helper
from .state import NOTICES, can_meet, close_pings, get_request, party, ping_of, require_live, transition

REPORT_LIMIT, REPORT_WINDOW = 10, 3600


def acknowledge_camera(db: Session, request_id: str, user_id: str) -> HelpRequest:
    """Each person says they read what not to show on camera before they can open the call."""
    req = get_request(db, request_id, lock=True)
    party(req, user_id)
    require_live(req)
    req.camera_ack = {**(req.camera_ack or {}), user_id: True}
    db.flush()
    return req


def session_for(db: Session, request_id: str, user_id: str, *, joining: bool = True) -> dict[str, Any]:
    """A fresh, short-lived call link for one of the two people. Re-checked on every call."""
    req = get_request(db, request_id)
    role = party(req, user_id)
    require_live(req)
    other = req.helper_id if role == "requester" else req.requester_id
    if not can_meet(db, user_id, other or ""):
        raise Conflict("This help session is not open.")
    jitsi.ensure_available()
    if not (req.camera_ack or {}).get(user_id):
        raise Conflict("Read the on-camera notice and agree to it before you join.")
    if joining and role == "helper" and req.helper_joined_at is None:
        req.helper_joined_at = utcnow()
    user = db.get(User, user_id)
    rec = recording_allowed(req)
    room = jitsi.room_for(req.room_name or "", user_id, user.display_name if user else "",
                          moderator=role == "requester", recording=rec)
    return {**room, "role": role, "notices": NOTICES, "instrument": req.instrument, "problem": req.problem}


def recording_allowed(req: HelpRequest) -> bool:
    c = req.recording_consent or {}
    return bool(req.helper_id and c.get(req.requester_id) and c.get(req.helper_id))


def set_recording_consent(db: Session, request_id: str, user_id: str, consent: bool) -> HelpRequest:
    req = get_request(db, request_id, lock=True)
    party(req, user_id)
    require_live(req)
    req.recording_consent = {**(req.recording_consent or {}), user_id: bool(consent)}
    db.flush()
    return req


def has_rated(db: Session, request_id: str, user_id: str) -> bool:
    return db.execute(select(Rating.id).where(Rating.request_id == request_id, Rating.rater_id == user_id)).first() is not None


def rate(db: Session, request_id: str, rater_id: str, stars: int, note: str = "", give_assist: bool = False) -> dict[str, Any]:
    req = get_request(db, request_id)
    role = party(req, rater_id)
    if req.state != "completed":
        raise Conflict("rate after the session")
    if not 1 <= stars <= 5:
        raise BadRequest("stars must be 1-5")
    ratee = req.helper_id if role == "requester" else req.requester_id
    try:
        with db.begin_nested():  # one rating per person and session, held by the database
            db.add(Rating(request_id=req.id, rater_id=rater_id, ratee_id=ratee or "", stars=stars, note=note[:1000]))
    except IntegrityError as exc:
        raise Conflict("already rated") from exc
    if role == "requester":
        h = get_helper(db, ratee or "")
        if h:
            h.rating_sum += stars
            h.rating_count += 1
    assist_id, thanks = None, None
    if give_assist and role == "requester" and ratee:
        assist_id, thanks = _give_assist(db, rater_id, ratee, req)
    db.flush()
    return {"rated": True, "assist_id": assist_id, "thanks": thanks}


def _give_assist(db: Session, giver: str, receiver: str, req: HelpRequest) -> tuple[str | None, str]:
    """A public thank-you through assists. The private rating note is never part of it."""
    try:
        from agora.modules.assists import api as assists

        with db.begin_nested():
            res = assists.give(db, giver, receiver, f"Helped me over my shoulder at the bench with {req.instrument}.",
                               context_kind="other", context_id=req.id)
    except FeatureUnavailable:
        return None, "unavailable"
    except Exception:  # noqa: BLE001 - the rating stands even if the thank-you is refused
        return None, "failed"
    assist_id = res.get("id") if isinstance(res, dict) else (str(res) if res else None)
    return assist_id, "sent"


def report(db: Session, request_id: str, reporter_id: str, reason: str, details: str = "") -> None:
    """Report the other person on a request. The server picks who that is, so a pinged helper can report a request
    without learning who wrote it."""
    req = get_request(db, request_id)
    if reporter_id == req.requester_id:
        target = req.helper_id
    elif reporter_id == req.helper_id or ping_of(db, req, reporter_id) is not None:
        target = req.requester_id
    else:
        raise NotFound("request not found")
    if not target:
        raise Conflict("There is nobody to report on this request.")
    from agora.modules.moderation import api as mod

    if not mod.allow_action(db, reporter_id, "overmyshoulder.report", REPORT_LIMIT, REPORT_WINDOW):
        raise Conflict("too many reports; try again later")
    context = f"Over My Shoulder request. Instrument: {req.instrument}. Problem: {req.problem}"
    text = f"{details.strip()}\n\n{context}".strip()
    if reporter_id in (req.requester_id, req.helper_id):
        mod.report(db, reporter_id, "user", target, reason, text)
    else:  # only asked: "my reports" and the export would name the person, so it is filed without the reporter
        mod.system_report(db, "user", target, reason, f"Reported by a helper who was asked. {text}", target_user_id=target)


def fallbacks(db: Session, request_id: str, requester_id: str) -> dict[str, Any]:
    """Payloads for one-tap conversion when nobody is awake."""
    req = get_request(db, request_id)
    if req.requester_id != requester_id:
        raise NotFound("request not found")
    question = f"[{req.instrument}] {req.problem}"
    return {
        "secondopinion": {"api": "secondopinion.api.escalate", "route": "POST /v1/secondopinion/escalations",
                          "payload": {"question": question, "context_kind": "overmyshoulder", "context_id": req.id,
                                      "confidential": True}},
        "missingpiece": {"route": "POST /v1/missingpiece/requests",
                         "payload": {"title": f"Hands-on help with {req.instrument}"[:300], "description": req.problem,
                                     "skills": req.instrument_tags[:20], "field": "", "offers": [], "visibility": "targeted"}},
    }


def to_secondopinion(db: Session, request_id: str, requester_id: str) -> dict[str, Any]:
    fb = fallbacks(db, request_id, requester_id)["secondopinion"]["payload"]
    req = get_request(db, request_id)
    if req.state not in ("dispatching", "unanswered") or (req.fallback or {}).get("secondopinion"):
        raise Conflict("This request cannot be sent for a second opinion now.")
    try:
        from agora.modules.secondopinion import api as so

        esc = so.escalate(db, requester_id, fb["question"], fb["context_kind"], fb["context_id"], confidential=True)
    except (ImportError, FeatureUnavailable) as exc:
        raise Conflict("Second Opinion is not available right now.") from exc
    req.fallback = {**(req.fallback or {}), "secondopinion": esc["id"]}
    db.flush()
    if transition(db, req, {"state": "dispatching"}, {"state": "cancelled", "next_wave_at": None}):
        close_pings(db, req)
    return esc
