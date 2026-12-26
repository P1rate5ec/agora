"""Routes for helpers (registry, on-call toggle, pings) and requesters (request, session, rating, fallbacks)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human, require_member_human
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.fieldlimits import CODE, ITEMS, TEXT

from . import service
from .models import HelpRequest, Ping
from .views import detail_view, helper_view

router = APIRouter(prefix="/overmyshoulder", tags=["overmyshoulder"])


class Window(BaseModel):
    days: list[int] = Field(default_factory=lambda: list(range(7)), max_length=ITEMS)
    start: str = Field(pattern='^\\d{2}:\\d{2}$', max_length=TEXT)
    end: str = Field(pattern='^\\d{2}:\\d{2}$', max_length=TEXT)


class HelperIn(BaseModel):
    skills_text: str = Field(default="", max_length=2000)
    instruments: list[str] = Field(default_factory=list, max_length=30)
    languages: list[str] = Field(default_factory=lambda: ["en"], max_length=10)
    timezone: str = Field("UTC", max_length=CODE)
    windows: list[Window] = Field(default_factory=list, max_length=14)
    active: bool = True


class OnCallIn(BaseModel):
    minutes: int = Field(ge=0, le=service.MAX_ON_CALL_MINUTES)


class RequestIn(BaseModel):
    instrument: str = Field(min_length=1, max_length=200)
    problem: str = Field(min_length=1, max_length=300)
    urgency: str = Field("normal", max_length=TEXT)
    languages: list[str] = Field(default_factory=list, max_length=5)


class ConsentIn(BaseModel):
    consent: bool


class AcceptIn(BaseModel):
    camera_notice: bool = False  # the helper read the on-camera notice


class ReportIn(BaseModel):
    reason: str = Field(max_length=CODE)
    details: str = Field(default="", max_length=1000)


class RateIn(BaseModel):
    stars: int = Field(ge=1, le=5)
    note: str = Field(default="", max_length=1000)
    give_assist: bool = False


@router.get("/notices")
def notices() -> dict:
    return service.NOTICES


@router.put("/helper")
def put_helper(body: HelperIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    h = service.upsert_helper(db, p.user_id, body.skills_text, body.instruments, body.languages, body.timezone,
                              [w.model_dump() for w in body.windows], body.active)
    return helper_view(h)


@router.get("/helper")
def get_helper(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    h = service.get_helper(db, p.user_id)
    if h is None:
        raise NotFound("not registered as a helper")
    return helper_view(h)


@router.delete("/helper", status_code=204)
def delete_helper(p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> None:
    service.remove_helper(db, p.user_id)


@router.post("/helper/on-call")
def on_call(body: OnCallIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    """'On call now' toggle with auto-expiry (max 4 h); minutes=0 turns it off."""
    return helper_view(service.set_on_call(db, p.user_id, body.minutes))


@router.post("/requests", status_code=201)
def create(body: RequestIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    req = service.create_request(db, p.user_id, body.instrument, body.problem, body.urgency, body.languages)
    return detail_view(db, req, p.user_id)


@router.get("/requests/mine")
def mine(p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(select(HelpRequest).where(HelpRequest.requester_id == p.user_id)
                      .order_by(HelpRequest.created_at.desc()).limit(50)).scalars().all()
    return [detail_view(db, service.advance(db, r), p.user_id) for r in rows]


@router.get("/pings")
def pings(p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> list[dict]:
    """Requests I was pinged for that are still open, plus my live sessions."""
    rows = db.execute(select(Ping).where(Ping.helper_id == p.user_id, Ping.status.in_(("pinged", "accepted")))
                      .order_by(Ping.created_at.desc()).limit(50)).scalars().all()
    out = []
    for ping in rows:
        req = db.get(HelpRequest, ping.request_id)
        if req is None or req.state not in ("dispatching", "matched") or not service.can_meet(db, req.requester_id, p.user_id):
            continue
        if req.state == "matched" and req.helper_id != p.user_id:
            continue
        out.append({**detail_view(db, req, p.user_id), "ping_status": ping.status})
    return out


@router.get("/helped")
def helped(p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> list[dict]:
    """My history as a helper: sessions that are over."""
    rows = db.execute(select(HelpRequest).where(HelpRequest.helper_id == p.user_id,
                                                HelpRequest.state.in_(("completed", "cancelled")))
                      .order_by(HelpRequest.created_at.desc()).limit(50)).scalars().all()
    return [detail_view(db, r, p.user_id) for r in rows]


def _visible(db: Session, request_id: str, user_id: str) -> HelpRequest:
    req = db.get(HelpRequest, request_id)
    if req is None:
        raise NotFound("request not found")
    if user_id in (req.requester_id, req.helper_id):
        return req
    if service.ping_of(db, req, user_id) is None or not service.can_meet(db, req.requester_id, user_id):
        raise NotFound("request not found")
    return req


@router.get("/requests/{request_id}")
def get_one(request_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return detail_view(db, service.advance(db, _visible(db, request_id, p.user_id)), p.user_id)


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"


@router.post("/requests/{request_id}/accept")
def accept(request_id: str, response: Response, body: AcceptIn | None = None,
           p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    """`session` is filled when the helper agreed to the on-camera notice; else agree, then GET .../session."""
    req = service.accept(db, request_id, p.user_id)
    session = None
    if body is not None and body.camera_notice:
        service.acknowledge_camera(db, req.id, p.user_id)
        session = service.session_for(db, req.id, p.user_id, joining=False)
        _no_store(response)
    return {**detail_view(db, req, p.user_id), "session": session}


@router.post("/requests/{request_id}/decline")
def decline(request_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    service.decline(db, request_id, p.user_id)
    return {"declined": True}


@router.post("/requests/{request_id}/leave")
def leave(request_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    service.leave(db, request_id, p.user_id)
    return {"left": True}


@router.post("/requests/{request_id}/camera-notice")
def camera_notice(request_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return detail_view(db, service.acknowledge_camera(db, request_id, p.user_id), p.user_id)


@router.get("/requests/{request_id}/session")
def session(request_id: str, response: Response, p: Principal = Depends(require_member_human),
            db: Session = Depends(get_db)) -> dict:
    _no_store(response)
    return service.session_for(db, request_id, p.user_id)


@router.post("/requests/{request_id}/recording-consent")
def recording(request_id: str, body: ConsentIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    req = service.set_recording_consent(db, request_id, p.user_id, body.consent)
    return {"recording_allowed": service.recording_allowed(req)}


@router.post("/requests/{request_id}/complete")
def complete(request_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return detail_view(db, service.complete(db, request_id, p.user_id), p.user_id)


@router.post("/requests/{request_id}/no-show")
def no_show(request_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return detail_view(db, service.no_show(db, request_id, p.user_id), p.user_id)


@router.post("/requests/{request_id}/cancel")
def cancel(request_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return detail_view(db, service.cancel(db, request_id, p.user_id), p.user_id)


@router.post("/requests/{request_id}/rate")
def rate(request_id: str, body: RateIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return service.rate(db, request_id, p.user_id, body.stars, body.note, body.give_assist)


@router.post("/requests/{request_id}/report", status_code=201)
def report(request_id: str, body: ReportIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    service.report(db, request_id, p.user_id, body.reason, body.details)
    return {"reported": True}


@router.get("/requests/{request_id}/fallbacks")
def fallbacks(request_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return service.fallbacks(db, request_id, p.user_id)


@router.post("/requests/{request_id}/fallback/secondopinion", status_code=201)
def to_secondopinion(request_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return service.to_secondopinion(db, request_id, p.user_id)
