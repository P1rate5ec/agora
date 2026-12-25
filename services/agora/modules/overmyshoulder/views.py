"""What a request and a helper profile look like to the person asking."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from .models import Helper, HelpRequest
from .registry import get_helper
from .session import has_rated, recording_allowed
from .state import NOTICES, aware, ping_of


def _iso(dt: datetime | None) -> str | None:
    d = aware(dt)
    return d.isoformat() if d else None


def request_view(req: HelpRequest, viewer_id: str | None = None) -> dict[str, Any]:
    full = viewer_id is None or viewer_id in (req.requester_id, req.helper_id)
    role = None
    if viewer_id is not None:
        role = "requester" if viewer_id == req.requester_id else "helper" if viewer_id == req.helper_id else "pinged"
    return {
        "id": req.id, "state": req.state, "instrument": req.instrument, "instrument_tags": req.instrument_tags,
        "problem": req.problem, "urgency": req.urgency, "languages": req.languages, "wave": req.wave,
        "requester_id": req.requester_id if full else None, "helper_id": req.helper_id if full else None,
        "you_are_helper": viewer_id is not None and viewer_id == req.helper_id, "role": role,
        "next_wave_at": _iso(req.next_wave_at), "matched_at": _iso(req.matched_at), "ended_at": _iso(req.ended_at),
        "recording_allowed": recording_allowed(req),
        "my_recording_consent": bool(full and viewer_id and (req.recording_consent or {}).get(viewer_id)),
        "my_camera_ack": bool(full and viewer_id and (req.camera_ack or {}).get(viewer_id)),
        "fallback": req.fallback if full else {}, "notices": NOTICES, "created_at": _iso(req.created_at),
    }


def detail_view(db: Session, req: HelpRequest, viewer_id: str) -> dict[str, Any]:
    """`request_view` plus the other person's name (only to the two of them) and what is left to do."""
    out = request_view(req, viewer_id)
    out.update(requester_name=None, helper_name=None, helper_rating=None, rated=False,
               my_ping=None)
    ping = ping_of(db, req, viewer_id)
    out["my_ping"] = ping.status if ping else None
    if viewer_id not in (req.requester_id, req.helper_id):
        return out
    from agora.modules.profile import api as profile

    ids = {u for u in (req.requester_id, req.helper_id) if u}
    names = profile.visible_names(db, ids, viewer_id)
    out["requester_name"], out["helper_name"] = names.get(req.requester_id), names.get(req.helper_id or "")
    h = get_helper(db, req.helper_id) if req.helper_id and req.helper_id in names else None
    if h and h.rating_count:
        out["helper_rating"] = round(h.rating_sum / h.rating_count, 1)
    out["rated"] = has_rated(db, req.id, viewer_id)
    return out


def helper_view(h: Helper) -> dict[str, Any]:
    until = aware(h.on_call_until)
    on_call = bool(until and until > utcnow())
    return {"user_id": h.user_id, "skills_text": h.skills_text, "instruments": h.instruments, "evidence": h.evidence,
            "languages": h.languages, "timezone": h.timezone, "windows": h.windows, "active": h.active,
            "on_call": on_call, "on_call_until": until.isoformat() if until and on_call else None,
            "sessions": h.sessions_count, "no_shows": h.no_show_count,
            "rating": round(h.rating_sum / h.rating_count, 2) if h.rating_count else None}
