"""Routes of the Front Desk. Order: desks, notes, the queue, asking, moderators, the public page."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human, require_member_human
from agora.core.db import get_db
from agora.fieldlimits import CODE, HASH, ID
from agora.modules.staffaudit import api as staffaudit

from . import answering, asking, notes, queue, staffside
from . import service as svc
from .models import Desk

router = APIRouter(prefix="/frontdesk", tags=["frontdesk"])
NO_STORE = {"Cache-Control": "no-store"}
# Short, so a takedown, a hidden question or a new answer shows within about two minutes on every cache.
PAGE_CACHE = {"Cache-Control": "public, max-age=30, s-maxage=60, stale-while-revalidate=60",
              "X-Content-Type-Options": "nosniff", "Vary": "Accept-Encoding, Origin"}


def optional_principal(request: Request, authorization: str | None = Header(default=None),
                       db: Session = Depends(get_db)) -> Principal | None:
    if not authorization:
        return None
    p = get_principal(authorization, db, request)  # with the request: the age gate and rate limit apply
    if p.is_agent:
        raise HTTPException(status_code=403, detail="AI agents cannot ask the front desk")
    return p


class CreateIn(BaseModel):
    identifier: str = Field(min_length=1, max_length=400)
    ai_answers: bool = False


class SettingsIn(BaseModel):
    away: bool | None = None
    away_message: str | None = Field(default=None, max_length=500)
    digest: str | None = Field(None, max_length=HASH)
    ai_answers: bool | None = None
    approve_first: int | None = Field(default=None, ge=0, le=svc.MAX_APPROVE_FIRST)
    allow_anonymous: bool | None = None


class StaffIn(BaseModel):
    user_id: str = Field(max_length=ID)


class NoteIn(BaseModel):
    title: str = Field(max_length=200)
    body: str = Field(max_length=8000)
    kind: str = Field("other", max_length=CODE)
    quotable: bool = False


class NotePatch(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=8000)
    kind: str | None = Field(None, max_length=CODE)
    quotable: bool | None = None


class AskIn(BaseModel):
    text: str = Field(max_length=2000)
    no_ai: bool = False  # the page said "no AI answers here" when the reader wrote this


class AnswerIn(BaseModel):
    text: str = Field(max_length=4000)
    save_as_note: bool = False
    note_title: str = Field(default="", max_length=200)
    quotable: bool = False
    publish: bool = False
    replace: bool = False
    from_draft: bool = False  # the text started from the AI's draft or answer


class ApproveIn(BaseModel):
    publish: bool = False


class PublishIn(BaseModel):
    published: bool = True


class IgnoreIn(BaseModel):
    ignore: bool = True


class ReportIn(BaseModel):
    reason: str = Field(max_length=100)
    details: str = Field(default="", max_length=2000)
    question_id: str | None = Field(None, max_length=ID)


class AskerReportIn(BaseModel):
    reason: str = Field(max_length=100)
    details: str = Field(default="", max_length=500)


class ModIn(BaseModel):
    reason: str = Field(default="", max_length=500)


# ------------------------------------------------------------------ desks (authors and helpers)
@router.post("/desks", status_code=201)
def create_desk(body: CreateIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    if not svc.allow(db, p.user_id, "frontdesk.create", 20, svc.DAY):
        raise svc.too_many("too many papers today; try again tomorrow")
    db.commit()  # each try looks the paper up at an outside service, so a failed one counts too
    return svc.desk_view(db, svc.create_desk(db, p.user_id, body.identifier, body.ai_answers), p.user_id)


@router.get("/desks/mine")
def my_desks(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return svc.my_desks(db, p.user_id)


@router.get("/desks/{desk_id}")
def get_desk(desk_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return svc.desk_view(db, svc.manage(db, desk_id, p.user_id), p.user_id)


@router.patch("/desks/{desk_id}")
def patch_desk(desk_id: str, body: SettingsIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    d = svc.manage(db, desk_id, p.user_id, owner_only=True)
    return svc.desk_view(db, svc.update_settings(db, d, **body.model_dump()), p.user_id)


@router.delete("/desks/{desk_id}")
def close_desk(desk_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    """Close the desk for good: its page, notes and questions are deleted."""
    svc.close_desk(db, svc.manage(db, desk_id, p.user_id, owner_only=True))
    return {"deleted": True}


@router.post("/desks/{desk_id}/staff", status_code=201)
def add_staff(desk_id: str, body: StaffIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    d = svc.manage(db, desk_id, p.user_id, owner_only=True)
    if not svc.allow(db, p.user_id, "frontdesk.invite_try", 40, svc.DAY):
        raise svc.too_many("too many invitations today; try again tomorrow")
    db.commit()  # refused tries count too: the answer must not be a way to test many members
    svc.add_staff(db, d, body.user_id)
    return svc.desk_view(db, d, p.user_id)


@router.post("/desks/{desk_id}/staff/accept")
def accept_staff(desk_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return svc.desk_view(db, svc.accept_staff(db, desk_id, p.user_id), p.user_id)


@router.delete("/desks/{desk_id}/staff/{user_id}")
def remove_staff(desk_id: str, user_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    """The owner removes a helper; a helper leaves (or declines the invitation) by naming themselves."""
    d = svc.remove_staff(db, desk_id, p.user_id, user_id)
    return svc.desk_view(db, d, p.user_id) if d is not None else {"left": True}


@router.get("/desks/{desk_id}/stats")
def desk_stats(desk_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return queue.stats(db, svc.manage(db, desk_id, p.user_id))


@router.post("/desks/{desk_id}/preview")
def preview(desk_id: str, body: AskIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    """What a reader would get for this question. Nothing is stored."""
    d = svc.manage(db, desk_id, p.user_id)
    _allow_ai(db, d)
    return answering.preview(db, d, body.text.strip())


def _allow_ai(db: Session, d: Desk) -> None:
    if not svc.allow(db, f"desk:{d.id}", "frontdesk.draft", 60, 3600):
        raise svc.too_many("too many AI requests for this desk; try again in a while")
    db.commit()  # no lock is held while the model writes


# ------------------------------------------------------------------ notes
@router.get("/desks/{desk_id}/notes")
def list_notes(desk_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return notes.list_notes(db, svc.manage(db, desk_id, p.user_id))


@router.post("/desks/{desk_id}/notes", status_code=201)
def add_note(desk_id: str, body: NoteIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    d = svc.manage(db, desk_id, p.user_id)
    return notes.note_view(notes.add_note(db, d, p.user_id, body.title, body.body, body.kind, body.quotable))


@router.patch("/desks/{desk_id}/notes/{note_id}")
def edit_note(desk_id: str, note_id: str, body: NotePatch, p: Principal = Depends(require_human),
              db: Session = Depends(get_db)) -> dict:
    return notes.note_view(notes.edit_note(db, svc.manage(db, desk_id, p.user_id), note_id, **body.model_dump()))


@router.delete("/desks/{desk_id}/notes/{note_id}")
def delete_note(desk_id: str, note_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    notes.delete_note(db, svc.manage(db, desk_id, p.user_id), note_id)
    return {"deleted": True}


# ------------------------------------------------------------------ the queue
@router.get("/desks/{desk_id}/questions")
def questions(desk_id: str, status: str | None = Query(None, max_length=CODE), limit: int = Query(50, ge=1, le=200),
              offset: int = Query(0, ge=0, le=100_000), p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return queue.list_questions(db, svc.manage(db, desk_id, p.user_id), status, limit, offset)


@router.get("/desks/{desk_id}/questions/{qid}")
def one_question(desk_id: str, qid: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return queue.staff_question_view(queue.get_question(db, svc.manage(db, desk_id, p.user_id), qid))


@router.post("/desks/{desk_id}/questions/{qid}/answer")
def answer(desk_id: str, qid: str, body: AnswerIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    d = svc.manage(db, desk_id, p.user_id)
    return queue.author_answer(db, d, qid, p.user_id, **body.model_dump())


@router.post("/desks/{desk_id}/questions/{qid}/draft")
def write_draft(desk_id: str, qid: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    """Ask the AI to draft an answer from all of the desk's notes. Staff only; nothing is sent to the reader."""
    d = svc.manage(db, desk_id, p.user_id)
    q = queue.get_question(db, d, qid)
    if q.status != "escalated":
        raise HTTPException(status_code=409, detail="this question is no longer waiting")
    _allow_ai(db, d)
    repeats = answering.draft(db, d, q)
    return {**queue.staff_question_view(q), "repeats_private_note": repeats}


@router.post("/desks/{desk_id}/questions/{qid}/approve")
def approve(desk_id: str, qid: str, body: ApproveIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return queue.approve(db, svc.manage(db, desk_id, p.user_id), qid, p.user_id, body.publish)


@router.post("/desks/{desk_id}/questions/{qid}/save-note", status_code=201)
def save_note(desk_id: str, qid: str, quotable: bool = False, p: Principal = Depends(require_human),
              db: Session = Depends(get_db)) -> dict:
    d = svc.manage(db, desk_id, p.user_id)
    return notes.note_view(queue.save_note(db, d, queue.get_question(db, d, qid, lock=True), p.user_id, "", quotable))


@router.post("/desks/{desk_id}/questions/{qid}/publish")
def publish(desk_id: str, qid: str, body: PublishIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    q = queue.get_question(db, svc.manage(db, desk_id, p.user_id), qid, lock=True)
    queue.set_published(db, q, body.published)
    return queue.staff_question_view(q)


@router.post("/desks/{desk_id}/questions/{qid}/dismiss")
def dismiss(desk_id: str, qid: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    q = queue.get_question(db, svc.manage(db, desk_id, p.user_id), qid, lock=True)
    queue.dismiss(db, q)
    return queue.staff_question_view(q)


@router.post("/desks/{desk_id}/questions/{qid}/ignore-asker")
def ignore_asker(desk_id: str, qid: str, body: IgnoreIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    """Take no more questions from this reader (or take them again). Who they are is not shown."""
    d = svc.manage(db, desk_id, p.user_id)
    q = queue.get_question(db, d, qid)
    queue.ignore_asker(db, d, q, body.ignore)
    return queue.staff_question_view(q)


@router.post("/desks/{desk_id}/questions/{qid}/report", status_code=201)
def report_asker(desk_id: str, qid: str, body: AskerReportIn, p: Principal = Depends(require_human),
                 db: Session = Depends(get_db)) -> dict:
    d = svc.manage(db, desk_id, p.user_id)
    staffside.report_asker(db, d, queue.get_question(db, d, qid), body.reason, body.details)
    return {"reported": True}


@router.post("/desks/{desk_id}/digest/send")
def send_digest(desk_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return {"sent": queue.flush_digest(db, svc.manage(db, desk_id, p.user_id), asked_for=True)}


# ------------------------------------------------------------------ asking
def _ask(db: Session, desk: Desk | None, body: AskIn, user_id: str | None, request: Request) -> dict:
    if desk is None:
        raise HTTPException(status_code=404, detail="desk not found", headers=NO_STORE)
    ip = request.client.host if request.client else ""  # behind the proxy uvicorn's --proxy-headers sets the real one
    q, token, use_ai = asking.submit(db, desk, body.text, user_id, ip, body.no_ai)
    db.commit()  # the question is safe before a model call that may be slow or fail, and no lock is held during it
    answering.settle(db, desk, q, use_ai)
    out = asking.asker_view(db, desk, q, token)
    return out if out["answered"] else {**out, "similar": asking.similar_published(db, desk, q)}


@router.post("/desks/{desk_id}/ask")
def ask_signed_in(desk_id: str, body: AskIn, request: Request, p: Principal = Depends(require_member_human),
                  db: Session = Depends(get_db)) -> dict:
    return _ask(db, svc.open_desk(db, Desk.id == desk_id), body, p.user_id, request)


@router.get("/asked")
def asked(limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0, le=100_000),
          p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    """The questions I asked at desks, with their answers."""
    return asking.my_questions(db, p.user_id, limit, offset)


# ------------------------------------------------------------------ moderators
@router.get("/staff/desks")
def staff_desks(show: Literal["unverified", "reported", "taken_down"] = "unverified",
                p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> list[dict]:
    """Staff: desks waiting for an author check, reported ones, or ones taken down (public paper details only)."""
    return staffaudit.audited(db, p, "frontdesk.desks_view", staffside.staff_desks(db, show), ("frontdesk_desks", show))


@router.get("/staff/questions")
def staff_questions(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> list[dict]:
    """Staff: reported questions still showing on a desk page. Never who asked."""
    staffaudit.record(db, p, "frontdesk.questions_view", (), ("frontdesk_questions", None))
    return staffside.staff_questions(db)


@router.get("/staff/outcomes")
def staff_outcomes(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    """Staff: the last 30 days in counts (no ids, no content)."""
    return staffside.outcomes(db)


def _moderate(db: Session, p: Principal, desk_id: str, action: str, reason: str = "") -> dict:
    d = staffside.moderate_desk(db, svc.get_desk(db, desk_id), action, reason, p.user_id)
    out = {"id": d.id, "slug": d.slug, "title": d.title, "status": d.status, "verified_author": d.verified}
    return staffaudit.audited(db, p, f"frontdesk.{action}", out, ("desk", desk_id), reason)


@router.post("/desks/{desk_id}/verify")
def verify(desk_id: str, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    return _moderate(db, p, desk_id, "verify")


@router.post("/desks/{desk_id}/takedown")
def takedown(desk_id: str, body: ModIn, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    return _moderate(db, p, desk_id, "takedown", body.reason)


@router.post("/desks/{desk_id}/restore")
def restore(desk_id: str, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    return _moderate(db, p, desk_id, "restore")


@router.post("/desks/{desk_id}/questions/{qid}/hide")
def hide(desk_id: str, qid: str, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    staffside.hide_question(db, queue.get_question(db, svc.get_desk(db, desk_id), qid, lock=True))
    staffaudit.record(db, p, "frontdesk.hide_question", [], ("desk_question", qid))
    return {"hidden": True}


# ------------------------------------------------------------------ public page (no auth)
def _public_desk(db: Session, slug: str) -> Desk:
    d = svc.open_desk(db, Desk.slug == slug)
    if d is None:
        raise HTTPException(status_code=404, detail="desk not found", headers=NO_STORE)
    return d


@router.get("/public/{slug}")
def public_page(slug: str, db: Session = Depends(get_db)) -> JSONResponse:
    page = svc.public_page(db, slug)
    if page is None:
        return JSONResponse({"detail": "desk not found"}, status_code=404, headers=NO_STORE)
    return JSONResponse(page, headers=PAGE_CACHE)


@router.post("/public/{slug}/ask")
def ask_public(slug: str, body: AskIn, request: Request, p: Principal | None = Depends(optional_principal),
               db: Session = Depends(get_db)) -> JSONResponse:
    return JSONResponse(_ask(db, svc.open_desk(db, Desk.slug == slug), body, p.user_id if p else None, request),
                        headers=NO_STORE)


@router.get("/public/{slug}/questions/{qid}")
def poll_question(slug: str, qid: str, x_asker_token: str = Header(default="", max_length=200),
                  p: Principal | None = Depends(optional_principal), db: Session = Depends(get_db)) -> JSONResponse:
    d = _public_desk(db, slug)
    q = asking.lookup(db, d, qid, p.user_id if p else None, x_asker_token)
    return JSONResponse(asking.asker_view(db, d, q), headers=NO_STORE)


class CheckIn(BaseModel):
    asker_token: str = Field(default="", max_length=200)


@router.post("/public/{slug}/questions/{qid}/check")
def check_question(slug: str, qid: str, body: CheckIn, p: Principal | None = Depends(optional_principal),
                   db: Session = Depends(get_db)) -> JSONResponse:
    """Same as the GET poll, token in the body: browsers on another origin cannot send X-Asker-Token (CORS)."""
    d = _public_desk(db, slug)
    q = asking.lookup(db, d, qid, p.user_id if p else None, body.asker_token)
    return JSONResponse(asking.asker_view(db, d, q), headers=NO_STORE)


@router.post("/public/{slug}/questions/{qid}/withdraw")
def withdraw_question(slug: str, qid: str, body: CheckIn, p: Principal | None = Depends(optional_principal),
                      db: Session = Depends(get_db)) -> JSONResponse:
    """The reader takes back a question that is still waiting: it is deleted."""
    d = _public_desk(db, slug)
    q = asking.lookup(db, d, qid, p.user_id if p else None, body.asker_token)
    asking.withdraw(db, d, queue.get_question(db, d, q.id, lock=True))
    return JSONResponse({"withdrawn": True}, headers=NO_STORE)


@router.post("/public/{slug}/report", status_code=201)
def report(slug: str, body: ReportIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    d = _public_desk(db, slug)
    return {"report_id": staffside.report(db, p.user_id, d, body.reason, body.details, body.question_id)}
