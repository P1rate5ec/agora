"""Answering surveys: who may see and answer one, anti-bot checks, withdrawal and reports."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agora.core import groups as cg
from agora.core.auth import age_passed
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import billing, cohorts
from . import service as svc
from .models import Survey, SurveyReport, SurveyResponse, SurveyStart
from .validation import check_answer, check_text

MIN_ACCOUNT_AGE_DAYS = 7
MIN_SECONDS_PER_QUESTION = 2
MAX_ANSWERS_PER_DAY = 20
REPORTS_TO_PAUSE = 3


def _count(db: Session, survey_id: str) -> int:
    return db.execute(select(func.count()).select_from(SurveyResponse).where(
        SurveyResponse.survey_id == survey_id, SurveyResponse.respondent_tag.not_like(cohorts.GONE + "%"))).scalar_one()


def eligible(db: Session, s: Survey, user_id: str) -> bool:
    """True if this person may see and answer `s` now. Never tells the owner anything."""
    if s.status != "live" or s.owner_id == user_id:
        return False
    if s.closes_at and svc.aware(s.closes_at) <= utcnow():
        return False
    user = db.get(User, user_id)
    if user is None or user.is_agent or user.status != "active" or not age_passed(user):
        return False
    if svc.blocked(db, s.owner_id, user_id):
        return False
    if s.audience == "group":
        return cg.is_member(db, s.group_id, user_id)
    created = svc.aware(user.created_at)
    if created and utcnow() - created < timedelta(days=MIN_ACCOUNT_AGE_DAYS):
        return False
    pref = svc.prefs_row(db, user_id)
    if not (pref and pref.opted_in) or (s.sponsored and not pref.show_sponsored):
        return False
    if _count(db, s.id) >= s.max_responses:
        return False
    return svc.matches(db, s, user_id)


def _response(db: Session, s: Survey, tag: str) -> SurveyResponse | None:
    return db.scalars(select(SurveyResponse).where(SurveyResponse.survey_id == s.id,
                                                   SurveyResponse.respondent_tag == tag)).first()


def _start(db: Session, s: Survey, user_id: str) -> SurveyStart | None:
    tag = svc.tag_for(s, user_id, "start")
    return db.scalars(select(SurveyStart).where(SurveyStart.survey_id == s.id,
                                                SurveyStart.respondent_tag == tag)
                      .order_by(SurveyStart.started_at)).first()


def answered(db: Session, s: Survey, tag: str) -> bool:
    return db.execute(select(SurveyResponse.id).where(
        SurveyResponse.survey_id == s.id, SurveyResponse.respondent_tag == tag)).first() is not None


def byline(db: Session, s: Survey) -> str:
    try:
        from agora.modules.profile import api as p
        persona = p.persona_for(db, s.owner_id)
        if persona and persona.get("pen_name"):
            return persona["pen_name"]
    except Exception:  # noqa: BLE001, S110
        pass
    return "An Agora research team"


def public_view(db: Session, s: Survey) -> dict[str, Any]:
    """What a respondent sees: never the owner's real identity, targeting reach or response counts."""
    qs = [{k: v for k, v in q.items() if k != "expected"} for q in s.questions]
    return {"id": s.id, "audience": s.audience, "title": s.title, "description": s.description,
            "by": s.sponsor_name if s.sponsored else byline(db, s),
            "sponsored": s.sponsored, "label": "Sponsored" if s.sponsored else None,
            "likes": s.likes, "dislikes": s.dislikes,
            "questions": qs, "consent_text": s.consent_text, "ethics": s.ethics, "raw_export": s.raw_export,
            "retention_days": s.retention_days, "min_k": s.min_k,
            "closes_at": s.closes_at.isoformat() if s.closes_at else None,
            "privacy": ("Answers are stored without your name or account. The team sees totals of at least "
                        f"{max(s.min_k, cohorts.BATCH)} people, never who answered"
                        + (". After it closes they may also download the answers as rows without names or times"
                           if s.raw_export else "")
                        + (". Written answers are shown to them word for word"
                           if any(q["type"] == "text" for q in s.questions) else "")
                        + ". You can withdraw your answers until the survey closes.")}


def available(db: Session, user_id: str) -> list[dict]:
    group_ids = [g.id for g in cg.groups_of(db, user_id)]
    stmt = select(Survey).where(Survey.status == "live").order_by(Survey.closes_at).limit(500)
    out = []
    for s in db.execute(stmt).scalars():
        if s.audience == "group" and s.group_id not in group_ids:
            continue
        if eligible(db, s, user_id) and not answered(db, s, svc.tag_for(s, user_id)):
            out.append({"id": s.id, "title": s.title, "audience": s.audience, "group_id": s.group_id,
                        "by": s.sponsor_name if s.sponsored else byline(db, s), "questions": len(s.questions),
                        "sponsored": s.sponsored, "label": "Sponsored" if s.sponsored else None,
                        "likes": s.likes, "dislikes": s.dislikes,
                        "closes_at": s.closes_at.isoformat() if s.closes_at else None})
        if len(out) >= 50:
            break
    return out


def answered_by(db: Session, user_id: str) -> list[dict]:
    """The surveys this person answered, so they can withdraw later. Worked out from their keyed tag per survey."""
    out = []
    for s in db.scalars(select(Survey).where(Survey.status.in_(("live", "paused", "closed")))
                        .order_by(Survey.closes_at.desc())):
        if answered(db, s, svc.tag_for(s, user_id)):
            svc.settle(db, s)
            out.append({"id": s.id, "title": s.title, "audience": s.audience,
                        "by": s.sponsor_name if s.sponsored else byline(db, s), "sponsored": s.sponsored,
                        "closes_at": s.closes_at.isoformat() if s.closes_at else None,
                        "can_withdraw": s.status in ("live", "paused")})
    return out


def open_for(db: Session, survey_id: str, user_id: str) -> dict:
    s = svc.get_survey(db, survey_id)
    tag = svc.tag_for(s, user_id)
    if answered(db, s, tag):
        raise Conflict("you already answered this survey")
    if not eligible(db, s, user_id):
        raise NotFound("survey not found")
    if _start(db, s, user_id) is None:
        db.add(SurveyStart(survey_id=s.id, respondent_tag=svc.tag_for(s, user_id, "start"), started_at=utcnow()))
        db.flush()
    return public_view(db, s)


def submit(db: Session, survey_id: str, user_id: str, consent: bool, answers: dict) -> dict:
    s = svc.get_survey(db, survey_id, lock=True)  # one at a time: the cap, the numbering and one answer each
    tag = svc.tag_for(s, user_id)
    if answered(db, s, tag):
        raise Conflict("you already answered this survey")
    if not eligible(db, s, user_id):
        raise NotFound("survey not found")
    if s.audience == "agora" and not consent:
        raise BadRequest("please read and accept the consent text first")
    start = _start(db, s, user_id)
    if start is None:
        raise BadRequest("open the survey before submitting")
    if (utcnow() - svc.aware(start.started_at)).total_seconds() < MIN_SECONDS_PER_QUESTION * len(s.questions):
        raise BadRequest("that was too fast; please take a moment to read each question")
    clean, excluded = {}, False
    for q in s.questions:
        if q["id"] not in answers or answers[q["id"]] in (None, "", []):
            if q["required"]:
                raise BadRequest(f"\u201c{q['text']}\u201d needs an answer")
            continue
        clean[q["id"]] = check_answer(q, answers[q["id"]])
        if q["type"] == "attention" and clean[q["id"]] != q["expected"]:
            excluded = True
    try:
        from agora.modules.moderation import api as mod
        # Counted under a keyed name for the day: a log of who answered when would undo the anonymity.
        who = "sv:" + svc.keyed(f"surveys:rate:{utcnow().date()}:{user_id}")[:60]
        if not mod.allow_action(db, who, "surveys.answer", MAX_ANSWERS_PER_DAY, 86400):
            raise Conflict("daily survey limit reached; try again tomorrow")
    except ImportError:
        pass
    cohorts.add(db, s, tag, clean, excluded)
    db.delete(start)
    db.flush()
    return {"status": "recorded", "can_withdraw_until": s.closes_at.isoformat() if s.closes_at else None}


def withdraw(db: Session, survey_id: str, user_id: str) -> dict:
    s = svc.get_survey(db, survey_id, lock=True)
    row = _response(db, s, svc.tag_for(s, user_id))
    if row is None:
        raise NotFound("no answers to withdraw")
    if s.status not in ("live", "paused"):
        raise Conflict("this survey has closed; answers can no longer be withdrawn")
    cohorts.remove(db, s, row)
    return {"status": "withdrawn"}


def too_many_reports(s: Survey) -> bool:
    return s.reports >= REPORTS_TO_PAUSE


def report(db: Session, survey_id: str, user_id: str, reason: str) -> dict:
    s = svc.get_survey(db, survey_id, lock=True)
    if not (eligible(db, s, user_id) or answered(db, s, svc.tag_for(s, user_id))):
        raise NotFound("survey not found")
    tag = svc.tag_for(s, user_id, "report")
    if db.execute(select(SurveyReport.id).where(SurveyReport.survey_id == s.id,
                                                SurveyReport.reporter_tag == tag)).first():
        return {"status": "already_reported"}
    check_text(reason)
    db.add(SurveyReport(survey_id=s.id, reporter_tag=tag, reason=reason[:200]))
    s.reports += 1
    cohorts.quiet(s)
    try:
        from agora.modules.moderation import api as mod
        mod.report(db, user_id, "other", f"survey:{s.id}", "other", reason[:200])
    except ImportError:
        pass
    if too_many_reports(s) and s.status == "live":
        s.status = "paused"
        notify(db, s.owner_id, "surveys.paused", "Your survey is paused for review", s.title, {"survey_id": s.id})
    db.flush()
    return {"status": "reported"}


def reported(db: Session, limit: int = 100) -> list[dict]:
    rows = db.scalars(select(Survey).where(or_(Survey.status == "paused", (Survey.status == "live") & (Survey.reports > 0)))
                      .order_by((Survey.status == "paused").desc(), Survey.reports.desc(), Survey.id).limit(limit))
    return [{"id": s.id, "title": s.title, "description": s.description, "status": s.status, "reports": s.reports,
             "questions": s.questions, "sponsored": s.sponsored, "payment_hold": s.payment_hold} for s in rows]


def moderate(db: Session, survey_id: str, action: str) -> dict:
    s = svc.get_survey(db, survey_id, lock=True)
    if action == "restore" and s.status == "paused" and s.payment_hold == "open":
        raise Conflict("the payment for this survey is contested at the bank; it goes on by itself if the bank keeps it")
    if action == "restore" and s.status == "paused":
        s.status, s.reports = "live", 0  # the same people cannot report twice; new reports count afresh
    elif action == "remove":
        if s.status == "in_review":  # it never ran
            billing.refund(db, s, "removed before review")
            s.review_status, s.closes_at = "none", utcnow()  # starts the retention clock
        elif s.status == "draft":
            billing.return_unused(db, s)
            s.closes_at = utcnow()
        s.status = "removed"
    else:
        raise Forbidden("action must be restore (paused surveys) or remove")
    db.flush()
    return {"survey_id": s.id, "status": s.status}
