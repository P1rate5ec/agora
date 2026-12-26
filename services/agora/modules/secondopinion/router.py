"""Routes: "Get a second opinion" from anywhere, the helper inbox, claim/answer/accept, expert opt-in."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.auth import (
    Principal,
    get_principal,
    require_human,
    require_member_human,
)
from agora.core.db import get_db
from agora.core.errors import BadRequest, NotFound
from agora.core.models import User
from agora.fieldlimits import CODE, ID
from agora.modules.account.api import require_member
from agora.modules.moderation import api as moderation
from agora.modules.staffaudit.api import staff_human

from . import asking, feedback, jobs, ladder, payment, service, views
from .models import AuditEvent, Candidate, Escalation, Expert

router = APIRouter(prefix="/secondopinion", tags=["secondopinion"])

Short = Annotated[str, StringConstraints(max_length=300)]
Reference = Annotated[str, StringConstraints(max_length=500)]
Reason = Literal["spam", "harassment", "hate", "sexual", "violence", "self_harm", "impersonation", "scam", "minor",
                 "other"]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100_000)]


class EscalateIn(BaseModel):
    question: str = Field(min_length=1, max_length=8000)
    context_kind: str = Field(default="other", max_length=64, pattern=r"^[a-z_]+$")
    context_id: str | None = Field(default=None, max_length=128)
    group_id: str | None = Field(None, max_length=ID)
    max_price_minor: int = Field(default=0, ge=0, le=100_000_00)
    deadline_minutes: int | None = Field(default=None, ge=5, le=60 * 24 * 14)
    confidential: bool = True
    exclude_institutions: list[Short] = Field(default_factory=list, max_length=20)


class ClaimIn(BaseModel):
    agree_confidentiality: bool = False


class AnswerIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    confidence: float | None = Field(default=None, ge=0, le=1)
    references: list[Reference] = Field(default_factory=list, max_length=20)


class AcceptIn(BaseModel):
    accepted: bool
    reason: str = Field(default="", max_length=2000)


class HelpfulIn(BaseModel):
    helpful: bool
    show_name: bool = False  # the asker's explicit choice: thank the helper by name (an assist)
    note: str = Field(default="", max_length=1000)


class ReportIn(BaseModel):
    reason: Reason
    details: str = Field(default="", max_length=1800)


class ExpertIn(BaseModel):
    fields: list[Annotated[str, StringConstraints(max_length=100)]] = Field(min_length=1, max_length=10)
    price_minor: int = Field(default=0, ge=0, le=100_000_00)
    currency: str = Field(default="USD", max_length=CODE, pattern=r"^[A-Za-z]{3}$")
    available: bool = True
    availability_note: str = Field(default="", max_length=300)
    institution: str = Field(default="", max_length=300)
    accepts_confidential: bool = True
    weekly_cap: int = Field(default=3, ge=1, le=20)


def _visible(db: Session, escalation_id: str, user_id: str) -> tuple[Escalation, dict]:
    esc = db.get(Escalation, escalation_id)
    view = views.view_for(db, esc, user_id) if esc else None
    if esc is None or view is None:
        raise NotFound("escalation not found")
    return esc, view


def _refused(gone: service.NoLongerOpen) -> JSONResponse:
    """The refusal, returned (not raised) so that what the service recorded with it is saved."""
    return JSONResponse({"detail": gone.detail}, status_code=gone.status_code)


@router.get("/config")
def config(p: Principal = Depends(get_principal)) -> dict:
    """What this server offers now, so clients show no control the API would refuse."""
    return {"paid": payment.paid_enabled(), "review_hours": service.REVIEW_HOURS,
            "claim_minutes": service.CLAIM_MINUTES}


@router.post("/escalations", status_code=201)
def escalate(body: EscalateIn, p: Principal = Depends(require_member), db: Session = Depends(get_db)) -> dict:
    """Humans escalate for themselves; an agent escalates on behalf of its owner (who stays answerable)."""
    requester, agent_id = p.user_id, None
    if p.is_agent:
        agent = db.get(User, p.user_id)
        if agent is None or not agent.owner_user_id:
            raise BadRequest("agent has no owner")
        requester, agent_id = agent.owner_user_id, p.user_id
    esc = asking.escalate(db, requester, body.question, body.context_kind, body.context_id, agent_id=agent_id,
                           group_id=body.group_id, max_price_minor=body.max_price_minor,
                           deadline_minutes=body.deadline_minutes, confidential=body.confidential,
                           exclude_institutions=body.exclude_institutions)
    return views.status(db, esc)


@router.get("/escalations/mine")
def mine(limit: Limit = 50, offset: Offset = 0, p: Principal = Depends(get_principal),
         db: Session = Depends(get_db)) -> list[dict]:
    col = Escalation.agent_id if p.is_agent else Escalation.requester_id
    rows = db.execute(select(Escalation).where(col == p.user_id).order_by(Escalation.created_at.desc(), Escalation.id)
                      .limit(limit).offset(offset)).scalars()
    # reads only: applying time-outs here would lock several questions in an order the job does not share. The job runs
    # every minute, and opening or acting on a question applies its own time-outs.
    return [views.status(db, e) for e in rows]


@router.get("/inbox")
def inbox(limit: Limit = 50, offset: Offset = 0, p: Principal = Depends(get_principal),
          db: Session = Depends(get_db)) -> list[dict]:
    """Questions I was asked to help with (teasers until I claim)."""
    cands = db.execute(select(Candidate).where(Candidate.user_id == p.user_id)
                       .order_by(Candidate.created_at.desc(), Candidate.id).limit(limit).offset(offset)).scalars().all()
    ids = [c.escalation_id for c in cands]
    escs = {e.id: e for e in db.execute(select(Escalation).where(Escalation.id.in_(ids))).scalars()} if ids else {}
    out = []
    for c in cands:
        esc = escs.get(c.escalation_id)
        if esc is None:
            continue
        out.append(views.responder_view(db, esc) if esc.claimed_by == p.user_id else views.teaser_view(db, esc, c))
    return out


@router.get("/escalations/{escalation_id}")
def get_one(escalation_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    esc, _ = _visible(db, escalation_id, p.user_id)
    service.advance(db, esc)
    return _visible(db, escalation_id, p.user_id)[1]


@router.post("/escalations/{escalation_id}/claim")
def claim(escalation_id: str, body: ClaimIn, p: Principal = Depends(require_member_human),
          db: Session = Depends(get_db)) -> Any:
    _visible(db, escalation_id, p.user_id)
    try:
        esc = service.claim(db, escalation_id, p.user_id, body.agree_confidentiality)
    except service.NoLongerOpen as gone:
        return _refused(gone)
    return views.responder_view(db, esc)


@router.post("/escalations/{escalation_id}/release")
def release(escalation_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    """The claimer gives the question back so someone else can take it."""
    _visible(db, escalation_id, p.user_id)
    service.release(db, escalation_id, p.user_id)
    return {"id": escalation_id, "released": True}


@router.post("/escalations/{escalation_id}/decline")
def decline(escalation_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    _visible(db, escalation_id, p.user_id)
    esc = service.decline(db, escalation_id, p.user_id)
    return {"id": esc.id, "declined": True}


@router.post("/escalations/{escalation_id}/answer")
def answer(escalation_id: str, body: AnswerIn, p: Principal = Depends(require_member_human),
           db: Session = Depends(get_db)) -> Any:
    _visible(db, escalation_id, p.user_id)
    try:
        esc = service.answer(db, escalation_id, p.user_id, body.text, body.confidence, body.references)
    except service.NoLongerOpen as gone:
        return _refused(gone)
    return views.responder_view(db, esc)


@router.post("/escalations/{escalation_id}/accept")
def accept(escalation_id: str, body: AcceptIn, p: Principal = Depends(require_member_human),
           db: Session = Depends(get_db)) -> dict:
    esc = service.accept(db, escalation_id, p.user_id, body.accepted, body.reason)
    return views.status(db, esc)


@router.post("/escalations/{escalation_id}/helpful")
def helpful(escalation_id: str, body: HelpfulIn, p: Principal = Depends(require_member_human),
            db: Session = Depends(get_db)) -> dict:
    return feedback.mark_helpful(db, escalation_id, p.user_id, body.helpful, body.note, body.show_name)


@router.post("/escalations/{escalation_id}/approve-spend")
def approve_spend(escalation_id: str, p: Principal = Depends(require_member_human),
                  db: Session = Depends(get_db)) -> dict:
    """The human owner approves a payment their agent could not authorise from its allowance."""
    return views.status(db, service.approve_spend(db, escalation_id, p.user_id))


@router.post("/escalations/{escalation_id}/cancel")
def cancel(escalation_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return views.status(db, service.cancel(db, escalation_id, p.user_id))


@router.post("/escalations/{escalation_id}/report", status_code=201)
def report(escalation_id: str, body: ReportIn, p: Principal = Depends(require_member_human),
           db: Session = Depends(get_db)) -> dict:
    """Abuse report by anyone who can see the escalation (requester, asked helper, claimer)."""
    _visible(db, escalation_id, p.user_id)
    return {"report_id": feedback.report(db, escalation_id, p.user_id, body.reason, body.details)}


@router.get("/escalations/{escalation_id}/audit")
def audit_trail(escalation_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    esc, _ = _visible(db, escalation_id, p.user_id)
    if p.user_id not in (esc.requester_id, esc.agent_id, esc.claimed_by):
        raise NotFound("escalation not found")
    rows = db.execute(select(AuditEvent).where(AuditEvent.escalation_id == esc.id)
                      .order_by(AuditEvent.created_at, AuditEvent.id).limit(200)).scalars()
    # a report is private to the person who made it
    return [{"action": r.action, "actor_is_you": r.actor_id == p.user_id, "details": r.details,
             "at": service.aware(r.created_at).isoformat()} for r in rows
            if r.action != "reported" or r.actor_id == p.user_id]


def _expert_view(db: Session, ex: Expert) -> dict:
    return {"user_id": ex.user_id, "fields": ex.fields, "price_minor": ex.price_minor, "currency": ex.currency,
            "available": ex.available, "availability_note": ex.availability_note, "institution": ex.institution,
            "accepts_confidential": ex.accepts_confidential, "weekly_cap": ex.weekly_cap, "evidence": ex.evidence,
            "verified": ladder.is_verified_expert(ex), "taken_this_week": ladder.claims_this_week(db, ex.user_id),
            "quality": ladder.quality(ex)}


def _my_expert(db: Session, user_id: str) -> Expert | None:
    return db.execute(select(Expert).where(Expert.user_id == user_id)).scalar_one_or_none()


@router.put("/expert")
def put_expert(body: ExpertIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    """Opt in (or update) as an outside expert. Evidence is recomputed from your verified works."""
    if body.price_minor and not payment.paid_enabled():
        raise BadRequest("paid answers are not available")
    fields = list(dict.fromkeys(f.strip() for f in body.fields if f.strip()))
    if not fields:
        raise BadRequest("name at least one field")
    ok, reasons = moderation.check_text(" ".join([*fields, body.availability_note, body.institution]))
    if not ok:
        from agora.modules.moderation.api import plain_reasons

        raise BadRequest("text not allowed: " + plain_reasons(reasons))
    ex = _my_expert(db, p.user_id)
    if ex is None:
        try:
            with db.begin_nested():
                ex = Expert(user_id=p.user_id)
                db.add(ex)
                db.flush()
        except IntegrityError:  # a double submit: use the row the other one made
            ex = _my_expert(db, p.user_id)
            assert ex is not None
    ex.fields, ex.price_minor, ex.currency = fields, body.price_minor, body.currency.upper()
    ex.available, ex.availability_note = body.available, body.availability_note.strip()
    ex.institution, ex.accepts_confidential = body.institution.strip(), body.accepts_confidential
    ex.weekly_cap = body.weekly_cap
    ex.evidence = ladder.compute_evidence(db, p.user_id, fields)
    ladder.embed_experts([ex])
    db.flush()
    return _expert_view(db, ex)


@router.get("/expert")
def get_expert(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    ex = _my_expert(db, p.user_id)
    if ex is None:
        raise NotFound("not registered as an expert")
    return _expert_view(db, ex)


@router.delete("/expert", status_code=204)
def delete_expert(p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> None:
    ex = _my_expert(db, p.user_id)  # opting out stays open to every human account, age-held ones too
    if ex is not None:
        db.delete(ex)


@router.get("/experts/{user_id}")
def expert_credentials(user_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    """Public credentials of an opted-in expert (name, paper evidence, quality). Anyone else -> 404."""
    ex = _my_expert(db, user_id)
    if ex is None or not moderation.may_reach(db, p.user_id, user_id):
        raise NotFound("expert not found")
    return ladder.credentials(db, user_id)


@router.get("/stats")
def stats(p: Principal = Depends(staff_human), db: Session = Depends(get_db)) -> dict:
    """Counts only: are questions getting answered?"""
    return jobs.stats(db)
