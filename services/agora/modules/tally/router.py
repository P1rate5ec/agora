"""Routes for "Has Anyone Tried This?". Every group route checks membership; askers see only their own tallies."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human, require_member_human
from agora.core.db import get_db
from agora.fieldlimits import CODE, ID, ITEMS, TEXT, Text

from . import inbox as inboxes
from . import notes as noting
from . import service as svc
from . import wording

router = APIRouter(prefix="/tally", tags=["tally"])

DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_human)]
Member = Annotated[Principal, Depends(require_member_human)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=10_000)]


class AskIn(BaseModel):
    text: str = Field(min_length=10, max_length=2000)
    tags: list[Text] = Field(default_factory=list, max_length=10)
    k: int = svc.DEFAULT_K
    wording_ok: bool = False  # the member saw the warning about naming a paper, person or lab
    replaces: str | None = Field(None, max_length=ID)  # withdraw this question of mine and ask this one instead


class WordingIn(BaseModel):
    text: str = Field(max_length=2000)


class RespondIn(BaseModel):
    choice: str = Field(max_length=TEXT)
    tried: bool | None = None
    outcome: str | None = Field(None, max_length=CODE)
    note: str | None = Field(default=None, max_length=1000)
    wording_ok: bool = False


class ReportIn(BaseModel):
    reason: str = Field(max_length=CODE)
    details: str = Field("", max_length=500)


class SettingsIn(BaseModel):
    opted_out: bool | None = None
    topics: list[Text] | None = Field(None, max_length=ITEMS)
    topics_only: bool | None = None


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    ai_ok: bool | None = None


class NoteEditIn(BaseModel):
    text: str | None = Field(None, min_length=1, max_length=5000)
    ai_ok: bool | None = None


# ---- asking ------------------------------------------------------------------------------------------------------
@router.post("/questions")
def ask(body: AskIn, p: Member, db: DB) -> dict:
    return svc.view(svc.ask(db, p.user_id, body.text, body.tags, body.k, body.wording_ok, body.replaces))


@router.post("/questions/check-wording")
def check_wording(body: WordingIn, p: Member) -> dict:
    """Does the text seem to name a paper, a person or a lab? Nothing is stored."""
    return {"warnings": wording.warnings(wording.flags(body.text))}


@router.get("/questions")
def my_questions(p: Me, db: DB, limit: Limit = 50, offset: Offset = 0) -> list[dict]:
    return svc.my_questions(db, p.user_id, limit, offset)


@router.get("/questions/{question_id}")
def question(question_id: str, p: Me, db: DB) -> dict:
    return svc.question_view(db, question_id, p.user_id)


@router.post("/questions/{question_id}/close")
def close(question_id: str, p: Human, db: DB) -> dict:
    return svc.close(db, question_id, p.user_id)


@router.delete("/questions/{question_id}")
def withdraw(question_id: str, p: Human, db: DB) -> dict:
    svc.withdraw(db, question_id, p.user_id)
    return {"deleted": True}


# ---- answering ---------------------------------------------------------------------------------------------------
@router.get("/groups")
def my_groups(p: Human, db: DB) -> list[dict]:
    return inboxes.my_groups(db, p.user_id)


@router.get("/groups/{group_id}/inbox")
def inbox(group_id: str, p: Me, db: DB, limit: Limit = 50, offset: Offset = 0) -> list[dict]:
    return inboxes.inbox(db, group_id, p.user_id, limit, offset)


@router.post("/inbox/{delivery_id}/draft")
def draft(delivery_id: str, p: Member, db: DB) -> dict:
    return inboxes.draft(db, delivery_id, p.user_id)


@router.post("/inbox/{delivery_id}/respond")
def respond(delivery_id: str, body: RespondIn, p: Member, db: DB) -> dict:
    return inboxes.respond(db, delivery_id, p.user_id, body.choice, body.tried, body.outcome, body.note, body.wording_ok)


@router.post("/inbox/{delivery_id}/check-wording")
def check_note(delivery_id: str, body: WordingIn, p: Member, db: DB) -> dict:
    return {"warnings": inboxes.check_note(db, delivery_id, p.user_id, body.text)}


@router.post("/inbox/{delivery_id}/report")
def report(delivery_id: str, body: ReportIn, p: Member, db: DB) -> dict:
    return inboxes.report(db, delivery_id, p.user_id, body.reason, body.details)


# ---- the group's settings and private notes ----------------------------------------------------------------------
@router.get("/groups/{group_id}/settings")
def get_settings(group_id: str, p: Me, db: DB) -> dict:
    return noting.get_settings(db, group_id, p.user_id)


@router.put("/groups/{group_id}/settings")
def settings(group_id: str, body: SettingsIn, p: Member, db: DB) -> dict:
    return noting.set_settings(db, group_id, p.user_id, body.opted_out, body.topics, body.topics_only)


@router.post("/groups/{group_id}/notes")
def add_note(group_id: str, body: NoteIn, p: Me, db: DB) -> dict:
    return noting.add_note(db, group_id, p.user_id, body.text, body.ai_ok)


@router.get("/groups/{group_id}/notes")
def notes(group_id: str, p: Me, db: DB, limit: Limit = 50, offset: Offset = 0) -> list[dict]:
    return noting.list_notes(db, group_id, p.user_id, limit, offset)


@router.put("/notes/{note_id}")
def edit_note(note_id: str, body: NoteEditIn, p: Member, db: DB) -> dict:
    return noting.edit_note(db, note_id, p.user_id, body.text, body.ai_ok)


@router.delete("/notes/{note_id}")
def delete_note(note_id: str, p: Human, db: DB) -> dict:
    noting.delete_note(db, note_id, p.user_id)
    return {"deleted": True}
