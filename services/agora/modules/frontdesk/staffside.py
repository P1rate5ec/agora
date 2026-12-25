"""Reports and Agora's moderators: desks to check, take down or restore, reported questions, and counts-only outcomes."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import service as svc
from .models import Desk, DeskNote, DeskQuestion

REPORT_REASONS = ("spam", "harassment", "hate", "sexual", "violence", "self_harm", "impersonation", "scam", "minor", "other")


def _reason(reason: str, details: str) -> tuple[str, str]:
    code = reason.strip().lower()
    return (code, details) if code in REPORT_REASONS else ("other", f"{reason[:100]}: {details}")


def report(db: Session, reporter_id: str, desk: Desk, reason: str, details: str, question_id: str | None) -> str:
    """A reader reports the desk, or a question that shows on its page (or their own). Any other id is "not found"."""
    from agora.modules.moderation import api as mod

    if not svc.allow(db, reporter_id, "frontdesk.report", 20, svc.DAY):
        raise svc.too_many("too many reports today; please contact support")
    target = f"frontdesk:desk:{desk.id}"
    if question_id:
        q = db.get(DeskQuestion, question_id)
        if q is None or q.desk_id != desk.id or q.status == "hidden" or not (q.published or q.asker_id == reporter_id):
            raise NotFound("question not found")
        q.report_count += 1
        target = f"frontdesk:question:{q.id}"
    else:
        desk.report_count += 1
    code, text = _reason(reason, details)
    rid = mod.report(db, reporter_id, "other", target, code, text[:2000])
    db.flush()
    return rid


def report_asker(db: Session, desk: Desk, q: DeskQuestion, reason: str, details: str) -> None:
    """The desk's staff report a question they received. Moderators get its text and, for a member, the account behind
    it; the desk never learns who that is."""
    from agora.modules.moderation import api as mod

    if not svc.allow(db, f"desk:{desk.id}", "frontdesk.report", 20, svc.DAY):
        raise svc.too_many("too many reports today; please contact support")
    code, text = _reason(reason, details)
    q.report_count += 1
    mod.system_report(db, "other", f"frontdesk:question:{q.id}", code,
                      f"Reported by the desk's staff. {text[:500]}\nThe question: {q.text[:1200]}", target_user_id=q.asker_id)
    db.flush()


def moderate_desk(db: Session, desk: Desk, action: str, reason: str = "", actor_id: str = "") -> Desk:
    if actor_id and svc.has_part_in(db, desk, actor_id):
        raise Forbidden("another moderator must decide about a desk you run")
    if desk.status == "superseded":
        raise Conflict("a proven author has opened this paper's desk")
    if action == "takedown":
        desk.status, desk.takedown_reason = "taken_down", reason[:500]
        title = "A moderator closed your paper's desk to readers"
    elif action == "restore":
        if desk.status != "taken_down":
            raise Conflict("this desk is not taken down")
        desk.status, desk.takedown_reason, desk.report_count = "active" if desk.verified else "pending_verification", "", 0
        title = "Your paper's desk is back"
    elif action == "verify":
        if desk.status != "pending_verification":
            raise Conflict("this desk is not waiting for an author check")
        desk.verified, desk.verification_method, desk.status = True, "moderator", "active"
        title = "Your paper's desk is open to readers"
    else:
        raise BadRequest("unknown action")
    notify(db, desk.owner_id, "frontdesk.desk", title, desk.title[:200], {"desk_id": desk.id})
    db.flush()
    return desk


def staff_desks(db: Session, show: str, limit: int = 100) -> list[dict[str, Any]]:
    q = select(Desk).order_by(Desk.report_count.desc(), Desk.created_at).limit(limit)
    if show == "unverified":
        q = q.where(Desk.status == "pending_verification")
    elif show == "reported":
        q = q.where(Desk.report_count > 0, Desk.status.not_in(("taken_down", "superseded")))
    else:
        q = q.where(Desk.status == "taken_down")
    return [{"id": d.id, "slug": d.slug, "title": d.title, "authors": svc.author_names(d), "doi": d.doi, "arxiv_id": d.arxiv_id,
             "owner_id": d.owner_id, "status": d.status, "verified": d.verified, "report_count": d.report_count,
             "takedown_reason": d.takedown_reason} for d in db.scalars(q)]


def staff_questions(db: Session, limit: int = 100) -> list[dict[str, Any]]:
    rows = db.execute(select(DeskQuestion, Desk).join(Desk, Desk.id == DeskQuestion.desk_id)
                      .where(DeskQuestion.report_count > 0, DeskQuestion.published.is_(True))
                      .order_by(DeskQuestion.report_count.desc(), DeskQuestion.created_at).limit(limit)).all()
    return [{"id": q.id, "desk_id": d.id, "desk_title": d.title, "text": q.text, "answer": q.answer,
             "report_count": q.report_count} for q, d in rows]


def hide_question(db: Session, q: DeskQuestion) -> None:
    q.status, q.published, q.draft_answer = "hidden", False, ""
    db.flush()


def outcomes(db: Session, days: int = 30) -> dict[str, int]:
    """Does the feature work? Counts only: never an id, a paper or a word."""
    since = utcnow() - timedelta(days=days)

    def n(model: Any, *where: Any) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    asked = DeskQuestion.created_at >= since
    return {
        "days": days, "desks_open": n(Desk, Desk.status == "active"), "desks_waiting_for_a_check": n(Desk, Desk.status == "pending_verification"),
        "asked": n(DeskQuestion, asked), "answered_by_author": n(DeskQuestion, asked, DeskQuestion.answered_by == "author"),
        "ai_answers_approved": n(DeskQuestion, asked, DeskQuestion.answered_by.in_(("approved", "assisted"))),
        "ai_answers": n(DeskQuestion, asked, DeskQuestion.answered_by == "desk"),
        "still_waiting": n(DeskQuestion, asked, DeskQuestion.status == "escalated"),
        "reported": n(DeskQuestion, asked, DeskQuestion.report_count > 0),
        "answers_kept_as_notes": n(DeskNote, DeskNote.created_at >= since, DeskNote.source_question_id.is_not(None)),
    }
