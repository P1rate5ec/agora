"""Publishing routes for overlay journals (AGORA_FLAG_JOURNALS=1, otherwise 404)."""
from __future__ import annotations

from fastapi import Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from agora.core.auth import Principal, require_member_human
from agora.core.errors import Forbidden
from agora.fieldlimits import CODE, ID, NAME, TEXT, Text
from agora.modules.staffaudit import api as staffaudit

from . import journals, submissions
from .base import DB, Human, Me, journals_on, router
from .common import get_manuscript, require_reader
from .models import PubJournal

FLAG = [Depends(journals_on)]
HUMAN = [Depends(require_member_human), *FLAG]  # who is asking comes before whether journals are switched on


class JournalIn(BaseModel):
    name: str = Field(max_length=NAME)
    field: str = Field(max_length=NAME)
    description: str = Field("", max_length=TEXT)
    policies: dict[str, Text] = Field({}, max_length=len(journals.POLICY_KEYS))


class JournalEdit(BaseModel):
    name: str | None = Field(None, max_length=NAME)
    field: str | None = Field(None, max_length=NAME)
    description: str | None = Field(None, max_length=TEXT)
    policies: dict[str, Text] | None = Field(None, max_length=len(journals.POLICY_KEYS))


class BoardIn(BaseModel):
    user_id: str = Field(max_length=ID)
    role: str = Field(max_length=CODE)


class AnswerIn(BaseModel):
    accept: bool


class ActivateIn(BaseModel):
    issn: str | None = Field(None, max_length=CODE)


class SelectIn(BaseModel):
    manuscript_id: str = Field(max_length=ID)


class DecisionIn(BaseModel):
    decision: str = Field(max_length=CODE)
    reasoning: str = Field(max_length=TEXT)


@router.get("/admin/journals", dependencies=FLAG)
def list_journals(db: DB, p: Principal = Depends(staffaudit.admin_human)):
    """Admin: every journal with what still blocks its activation."""
    rows = db.scalars(select(PubJournal).order_by(PubJournal.created_at.desc()).limit(100))
    return staffaudit.audited(db, p, "publishing.journals_view", [journals.journal_view(db, j, staff=True) for j in rows],
                              ("publishing_journals", None))


@router.post("/journals", status_code=201, dependencies=FLAG)
def create_journal(body: JournalIn, db: DB, p: Principal = Depends(staffaudit.admin_human)):
    j = journals.create_journal(db, p.user_id, body.name, body.field, body.policies, body.description)
    staffaudit.record(db, p, "publishing.journal_create", (), ("publishing_journal", j.id))
    return journals.journal_view(db, j, staff=True)


@router.get("/journals", dependencies=FLAG)
def journals_for_me(p: Me, db: DB):
    return journals.list_for(db, p.user_id, p.is_admin)


@router.get("/journals/{jid}", dependencies=FLAG)
def get_journal(jid: str, p: Me, db: DB):
    j = journals.get_journal(db, jid)
    journals.require_visible(db, j, p.user_id, p.is_admin)
    return {**journals.journal_view(db, j, p.user_id, staff=p.is_admin), "articles": submissions.articles(db, j),
            "can_edit": p.is_admin or _is_chief(db, jid, p.user_id), "is_admin": p.is_admin}


def _is_chief(db: DB, jid: str, user_id: str) -> bool:
    m = journals.role_of(db, jid, user_id)
    return m is not None and m.role == "editor_in_chief"


@router.patch("/journals/{jid}", dependencies=HUMAN)
def edit_journal(jid: str, body: JournalEdit, p: Human, db: DB):
    """Name, description and policies: the editor in chief or an admin."""
    j = journals.get_journal(db, jid)
    journals.require_visible(db, j, p.user_id, p.is_admin)
    if not p.is_admin and not _is_chief(db, jid, p.user_id):
        raise Forbidden("only the editor in chief or an admin can change this")
    j = journals.update_journal(db, j, body.name, body.field, body.description, body.policies)
    if p.is_admin:
        staffaudit.record(db, p, "publishing.journal_edit", (), ("publishing_journal", jid))
    return journals.journal_view(db, j, p.user_id, staff=p.is_admin)


@router.post("/journals/{jid}/board", status_code=201, dependencies=FLAG)
def add_board(jid: str, body: BoardIn, db: DB, p: Principal = Depends(staffaudit.admin_human)):
    """Invite someone to the board, or change a member's role."""
    j = journals.get_journal(db, jid)
    journals.add_board_member(db, j, body.user_id, body.role)
    staffaudit.record(db, p, "publishing.board_add", [body.user_id], ("publishing_journal", jid), body.role)
    return journals.journal_view(db, j, staff=True)


@router.post("/journals/{jid}/board/answer", status_code=204, dependencies=HUMAN)
def answer_board(jid: str, body: AnswerIn, p: Human, db: DB) -> None:
    journals.answer_board_invitation(db, journals.get_journal(db, jid), p.user_id, body.accept)


@router.delete("/journals/{jid}/board/{user_id}", status_code=204, dependencies=HUMAN)
def remove_board(jid: str, user_id: str, p: Human, db: DB) -> None:
    """An admin removes a member, or a member leaves the board."""
    j = journals.get_journal(db, jid)
    if user_id != p.user_id:
        if not p.is_admin:
            raise Forbidden("only an admin can remove someone else")
        staffaudit.record(db, p, "publishing.board_remove", [user_id], ("publishing_journal", jid))
    journals.remove_board_member(db, j, user_id)


@router.post("/journals/{jid}/activate", dependencies=FLAG)
def activate(jid: str, body: ActivateIn, db: DB, p: Principal = Depends(staffaudit.admin_human)):
    j = journals.activate(db, journals.get_journal(db, jid), body.issn)
    staffaudit.record(db, p, "publishing.journal_activate", (), ("publishing_journal", jid))
    return journals.journal_view(db, j, staff=True)


# ---- papers in a journal ----

@router.get("/journals/{jid}/candidates", dependencies=HUMAN)
def candidates(jid: str, p: Human, db: DB):
    """Board: posted, reviewed preprints that no journal is considering."""
    return submissions.candidates(db, journals.get_journal(db, jid), p.user_id)


@router.get("/journals/{jid}/submissions", dependencies=HUMAN)
def board_list(jid: str, p: Human, db: DB):
    return submissions.list_for_board(db, journals.get_journal(db, jid), p.user_id)


@router.post("/journals/{jid}/submissions", status_code=201, dependencies=HUMAN)
def select_for_journal(jid: str, body: SelectIn, p: Human, db: DB):
    """An editor picks a reviewed preprint."""
    return submissions.submission_view(db, submissions.select_preprint(db, journals.get_journal(db, jid), p.user_id,
                                                                       body.manuscript_id))


@router.post("/journals/{jid}/submit", status_code=201, dependencies=HUMAN)
def submit_to_journal(jid: str, body: SelectIn, p: Human, db: DB):
    """An author sends their reviewed preprint to the journal."""
    ms = get_manuscript(db, body.manuscript_id)
    require_reader(db, ms, p.user_id)
    return submissions.submission_view(db, submissions.submit_by_author(db, journals.get_journal(db, jid), ms, p.user_id),
                                       for_editor=False)


@router.get("/manuscripts/{ms_id}/submissions", dependencies=FLAG)
def of_manuscript(ms_id: str, p: Me, db: DB):
    ms = get_manuscript(db, ms_id)
    require_reader(db, ms, p.user_id)
    return submissions.list_for_manuscript(db, ms, p.user_id)


@router.get("/journals/{jid}/submissions/{sid}", dependencies=HUMAN)
def desk(jid: str, sid: str, p: Human, db: DB):
    """Board: the paper, its reviews, the screening report and earlier decisions."""
    return submissions.desk_view(db, journals.get_journal(db, jid), sid, p.user_id)


@router.post("/journals/{jid}/submissions/{sid}/decision", status_code=201, dependencies=HUMAN)
def decide(jid: str, sid: str, body: DecisionIn, p: Human, db: DB):
    submissions.decide(db, journals.get_journal(db, jid), p.user_id, sid, body.decision, body.reasoning)
    return submissions.submission_view(db, submissions.get(db, jid, sid))


def _author_sub(db: DB, jid: str, sid: str, user_id: str):
    sub = submissions.get(db, jid, sid)
    require_reader(db, get_manuscript(db, sub.manuscript_id), user_id, "submission")
    return sub


@router.post("/journals/{jid}/submissions/{sid}/consent", dependencies=HUMAN)
def consent(jid: str, sid: str, p: Human, db: DB):
    sub = submissions.get(db, jid, sid)
    if journals.role_of(db, jid, p.user_id) is None:  # an editor may know of it, and is told that only authors agree
        _author_sub(db, jid, sid, p.user_id)
    submissions.consent_to_publish(db, sub, p.user_id)
    return {"ok": True}


@router.post("/journals/{jid}/submissions/{sid}/resubmit", dependencies=HUMAN)
def resubmit(jid: str, sid: str, p: Human, db: DB):
    """An author sends the revised, re-reviewed version after a "revise" decision."""
    _author_sub(db, jid, sid, p.user_id)
    return submissions.submission_view(db, submissions.resubmit(db, journals.get_journal(db, jid), sid, p.user_id), for_editor=False)


@router.post("/journals/{jid}/submissions/{sid}/withdraw", dependencies=HUMAN)
def withdraw(jid: str, sid: str, p: Human, db: DB):
    _author_sub(db, jid, sid, p.user_id)
    return submissions.submission_view(db, submissions.withdraw(db, journals.get_journal(db, jid), sid, p.user_id), for_editor=False)


@router.post("/journals/{jid}/submissions/{sid}/publish", dependencies=HUMAN)
def publish(jid: str, sid: str, p: Human, db: DB):
    return submissions.submission_view(db, submissions.publish_article(db, journals.get_journal(db, jid), p.user_id, sid))
