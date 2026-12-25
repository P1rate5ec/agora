from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_member_human
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.fieldlimits import CODE

from . import service
from .models import RefereeSession
from .runner import availability
from .screening import MAX_LEN, MAX_QUESTIONS, notes, screen_questions

router = APIRouter(prefix="/referee", tags=["referee"])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_member_human)]


Question = Annotated[str, Field(max_length=800)]


class Party(BaseModel):
    kind: str = Field(pattern='^(user|group)$', max_length=CODE)
    id: str = Field(max_length=64)


class ProposeIn(BaseModel):
    party_a: Party
    party_b: Party
    questions: list[Question] = Field(min_length=1, max_length=5)
    purpose: str = Field(default="", max_length=1000)


class QuestionsIn(BaseModel):
    questions: list[Question] = Field(min_length=1, max_length=5)


class ApproveIn(BaseModel):
    version: int = Field(ge=1, le=1_000_000)


class SecretIn(BaseModel):
    content: str = Field(min_length=1, max_length=service.MAX_SECRET_CHARS)


def _view(db: Session, s: RefereeSession, user_id: str) -> dict:
    side = service.viewing_side(db, s, user_id)
    if side is None:
        raise NotFound("this check was not found")
    return service.to_dict(db, s, side, user_id)


@router.get("/info")
def info(me: Me) -> dict:
    """Is a referee set up here, where does it read the texts, and what are the limits?"""
    return {**availability(), "max_questions": MAX_QUESTIONS, "max_question_chars": MAX_LEN,
            "cooldown_days": service.cooldown_days()}


@router.post("/screen")
def screen(body: QuestionsIn, me: Me) -> dict:
    qs, problems = screen_questions(body.questions)
    return {"ok": not problems, "questions": qs, "problems": {str(k): v for k, v in problems.items()},
            "notes": notes(qs, availability()["overlap_only"])}


@router.post("/sessions")
def propose(body: ProposeIn, db: DB, me: Human) -> dict:
    s = service.propose(db, me.user_id, body.party_a.kind, body.party_a.id, body.party_b.kind, body.party_b.id,
                        body.questions, body.purpose)
    return _view(db, s, me.user_id)


@router.get("/sessions")
def mine(db: DB, me: Me) -> list[dict]:
    return service.list_for(db, me.user_id)


@router.get("/sessions/{session_id}")
def get(session_id: str, db: DB, me: Me) -> dict:
    return _view(db, service.get_session(db, session_id), me.user_id)


@router.put("/sessions/{session_id}/questions")
def edit(session_id: str, body: QuestionsIn, db: DB, me: Human) -> dict:
    return _view(db, service.edit_questions(db, session_id, me.user_id, body.questions), me.user_id)


@router.post("/sessions/{session_id}/approve")
def approve(session_id: str, body: ApproveIn, db: DB, me: Human) -> dict:
    return _view(db, service.approve(db, session_id, me.user_id, body.version), me.user_id)


@router.post("/sessions/{session_id}/secret")
def secret(session_id: str, body: SecretIn, db: DB, me: Human) -> dict:
    return _view(db, service.submit_secret(db, session_id, me.user_id, body.content), me.user_id)


@router.post("/sessions/{session_id}/cancel")
def cancel(session_id: str, db: DB, me: Human) -> dict:
    return _view(db, service.cancel(db, session_id, me.user_id), me.user_id)


@router.get("/sessions/{session_id}/audit")
def audit(session_id: str, db: DB, me: Me) -> list[dict]:
    s = service.get_session(db, session_id)
    side = service.viewing_side(db, s, me.user_id)
    if side is None:
        raise NotFound("this check was not found")
    return service.audit_view(db, s, side, me.user_id)
