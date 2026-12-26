"""Routes for polls and surveys. Owners never get respondent identities; respondents never get owner identities."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import (
    Principal,
    get_principal,
    require_adult_human,
    require_human,
    require_member_human,
)
from agora.core.db import get_db
from agora.fieldlimits import CODE, ID, ITEMS, LINE, TEXT
from agora.modules.staffaudit import api as staffaudit
from agora.modules.tripwire.api import exports_open

from . import ads, billing, social, taking
from . import results as res
from . import service as svc
from .models import Survey

router = APIRouter(prefix="/surveys", tags=["surveys"])


class SurveyIn(BaseModel):
    audience: str = Field("agora", max_length=CODE)
    group_id: str | None = Field(None, max_length=ID)
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    questions: list[dict[str, Any]] | None = Field(default=None, max_length=svc.MAX_QUESTIONS)
    targeting: dict[str, list[str]] | None = Field(None, max_length=ITEMS)
    consent_text: str | None = Field(default=None, max_length=10000)
    ethics: dict[str, Any] | None = None
    raw_export: bool | None = None
    retention_days: int | None = None
    min_k: int | None = None
    sponsored: bool | None = None
    sponsor_name: str | None = Field(default=None, max_length=200)


class AnswerIn(BaseModel):
    consent: bool = False
    answers: dict[str, Any]


class PublishIn(BaseModel):
    pay: Literal["card", "wallet"] = "wallet"


class ExtendIn(BaseModel):
    days: int = Field(ge=1, le=60)


class PrefsIn(BaseModel):
    opted_in: bool | None = None
    interests: list[str] | None = Field(default=None, max_length=20)
    show_sponsored: bool | None = None


class ReactIn(BaseModel):
    value: str = Field(max_length=TEXT)


class CommentIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class ReviewIn(BaseModel):
    decision: str = Field(max_length=CODE)
    reason: str = Field("", max_length=LINE)
    note: str = Field(default="", max_length=2000)


class ReportIn(BaseModel):
    reason: str = Field(default="", max_length=200)


class ModerateIn(BaseModel):
    action: str = Field(max_length=CODE)
    note: str = Field(default="", max_length=500)  # kept in the staff audit log


def owner_view(s: Survey) -> dict:
    return {"id": s.id, "audience": s.audience, "group_id": s.group_id, "title": s.title, "description": s.description,
            "questions": s.questions, "targeting": s.targeting, "consent_text": s.consent_text, "ethics": s.ethics,
            "raw_export": s.raw_export, "retention_days": s.retention_days, "min_k": s.min_k, "status": s.status,
            "max_responses": s.max_responses, "duration_days": s.duration_days, "paid": s.paid,
            "price_minor": s.price_minor, "currency": s.currency, "sponsored": s.sponsored,
            "sponsor_name": s.sponsor_name, "review_status": s.review_status, "review_reason": s.review_reason,
            "review_note": s.review_note, "payment_hold": s.payment_hold, "likes": s.likes, "dislikes": s.dislikes,
            "closes_at": s.closes_at.isoformat() if s.closes_at else None}


def _data(body: SurveyIn) -> dict:
    return body.model_dump(exclude_unset=True)


@router.get("/pricing")
def pricing(db: Session = Depends(get_db)) -> dict:
    return {"group_polls": "free", "currency": svc.price_currency(),
            "paid_available": billing.paid_available(db), "card_available": billing.card_available(db),
            "agora_survey": {"price_minor": svc.price_minor(), "max_responses": 300, "duration_days": 30},
            "sponsored_survey": {"price_minor": svc.ad_price_minor(), "max_responses": 300, "duration_days": 30,
                                 "review": "reviewed by Agora before it goes live; refunded if refused"}}


@router.post("", status_code=201)
def create(body: SurveyIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return owner_view(svc.create(db, p.user_id, _data(body)))


@router.get("/mine")
def mine(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return [owner_view(s) for s in svc.mine(db, p.user_id)]


@router.get("/answered")
def answered(p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> list[dict]:
    """Surveys I answered (so I can still withdraw)."""
    return taking.answered_by(db, p.user_id)


@router.get("/available")
def available(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return [] if p.is_agent else taking.available(db, p.user_id)


@router.get("/prefs")
def get_prefs(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return svc.get_prefs(db, p.user_id)


@router.put("/prefs")
def put_prefs(body: PrefsIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return svc.set_prefs(db, p.user_id, body.opted_in, body.interests, body.show_sponsored)


@router.get("/review/queue")
def review_queue(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> list[dict]:
    staffaudit.record(db, p, "surveys.ads_view", (), ("surveys_ads", None))
    return ads.queue(db)


@router.get("/moderation/queue")
def reported_queue(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> list[dict]:
    """Staff: surveys members reported (paused ones first): the public survey text and a count, never who reported."""
    staffaudit.record(db, p, "surveys.reported_view", (), ("surveys_reported", None))
    return taking.reported(db)


@router.post("/{survey_id}/review")
def review(survey_id: str, body: ReviewIn, p: Principal = Depends(staffaudit.staff_human),
           db: Session = Depends(get_db)) -> dict:
    out = ads.review(db, survey_id, p.user_id, body.decision, body.reason, body.note)
    staffaudit.record(db, p, "surveys.ad_" + body.decision, [svc.get_survey(db, survey_id).owner_id], ("survey", survey_id), body.note)
    return out


@router.post("/{survey_id}/reaction")
def react(survey_id: str, body: ReactIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return social.react(db, survey_id, p.user_id, body.value)


@router.get("/{survey_id}/reaction")
def reaction(survey_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return social.reaction_of(db, survey_id, p.user_id)


@router.get("/{survey_id}/comments")
def comments(survey_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return social.comments(db, survey_id, p.user_id)


@router.post("/{survey_id}/comments", status_code=201)
def comment(survey_id: str, body: CommentIn, p: Principal = Depends(require_human),
            db: Session = Depends(get_db)) -> dict:
    return social.add_comment(db, survey_id, p.user_id, body.text)


@router.delete("/comments/{comment_id}")
def remove_comment(comment_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return social.remove_comment(db, comment_id, p.user_id, p.is_moderator)


@router.post("/comments/{comment_id}/report")
def report_comment(comment_id: str, body: ReportIn, p: Principal = Depends(require_human),
                   db: Session = Depends(get_db)) -> dict:
    return social.report_comment(db, comment_id, p.user_id, body.reason)


@router.get("/{survey_id}")
def get(survey_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    s = svc.owned(db, survey_id, p.user_id)
    return {**owner_view(s), "payment": billing.waiting(db, s)}


@router.patch("/{survey_id}")
def patch(survey_id: str, body: SurveyIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    data = {k: v for k, v in _data(body).items() if k not in ("audience", "group_id")}
    return owner_view(svc.update(db, survey_id, p.user_id, data))


@router.get("/{survey_id}/reach")
def reach(survey_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return svc.reach_estimate(db, survey_id, p.user_id)


@router.post("/{survey_id}/publish")
def publish(survey_id: str, response: Response, body: PublishIn | None = None,
            p: Principal = Depends(require_adult_human),  # paid: 18+
            db: Session = Depends(get_db), x_agora_client: str | None = Header(None, max_length=40),
            user_agent: str | None = Header(None, max_length=1000, include_in_schema=False)) -> dict:
    """402 with the payment page while the price is not paid. By card the survey goes live by itself once it is."""
    out = svc.publish(db, survey_id, p.user_id, body.pay if body else "wallet", x_agora_client, user_agent)
    if out.get("status") == "payment_required":
        response.status_code = 402
    return out


@router.post("/{survey_id}/close")
def close(survey_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return owner_view(svc.close(db, survey_id, p.user_id))


@router.post("/{survey_id}/duplicate", status_code=201)
def duplicate(survey_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return owner_view(svc.duplicate(db, survey_id, p.user_id))


@router.post("/{survey_id}/extend")
def extend(survey_id: str, body: ExtendIn, p: Principal = Depends(require_member_human),
           db: Session = Depends(get_db)) -> dict:
    return owner_view(svc.extend(db, survey_id, p.user_id, body.days))


@router.delete("/{survey_id}", status_code=204)
def delete(survey_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> Response:
    svc.delete(db, survey_id, p.user_id)
    return Response(status_code=204)


@router.get("/{survey_id}/results")
def results(survey_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return res.results(db, survey_id, p.user_id)


@router.get("/{survey_id}/export", dependencies=[Depends(exports_open)])
def export(survey_id: str, format: str = "json", p: Principal = Depends(require_human),
           db: Session = Depends(get_db)) -> Response:
    media, body = res.export(db, survey_id, p.user_id, "csv" if format == "csv" else "json")
    ext = "csv" if media == "text/csv" else "json"
    return Response(content=body, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="survey-{survey_id}.{ext}"'})


@router.get("/{survey_id}/take")
def take(survey_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return taking.open_for(db, survey_id, p.user_id)


@router.post("/{survey_id}/answers")
def answer(survey_id: str, body: AnswerIn, p: Principal = Depends(require_member_human),
           db: Session = Depends(get_db)) -> dict:
    return taking.submit(db, survey_id, p.user_id, body.consent, body.answers)


@router.delete("/{survey_id}/answers/mine")
def withdraw(survey_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return taking.withdraw(db, survey_id, p.user_id)


@router.post("/{survey_id}/report")
def report(survey_id: str, body: ReportIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return taking.report(db, survey_id, p.user_id, body.reason)


@router.post("/{survey_id}/moderate")
def moderate(survey_id: str, body: ModerateIn, p: Principal = Depends(staffaudit.staff_human),
             db: Session = Depends(get_db)) -> dict:
    out = taking.moderate(db, survey_id, body.action)
    staffaudit.record(db, p, "surveys." + body.action, [svc.get_survey(db, survey_id).owner_id], ("survey", survey_id), body.note)
    return out
