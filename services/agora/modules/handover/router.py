"""Routes for "Unfinished Business": my handovers (author only), group documents, and stalled projects."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_adult_human, require_human
from agora.core.db import get_db

from . import documents as doc
from . import interview as iv
from . import offers as of
from . import stalled as st

router = APIRouter(prefix="/handover", tags=["handover"])


class StartIn(BaseModel):
    group_id: str = Field(min_length=1, max_length=64)
    person_id: str | None = Field(default=None, max_length=64)  # group admins: ask this member


class AiIn(BaseModel):
    use_ai: bool


class SavedIn(BaseModel):
    turn: int = Field(ge=0)
    text: str = Field(max_length=5000)


class AnswerIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    turn: int | None = Field(default=None, ge=0)


class SkipIn(BaseModel):
    turn: int | None = Field(default=None, ge=0)


class EditAnswerIn(BaseModel):
    text: str = Field(max_length=5000)


class DraftIn(BaseModel):
    text: str = Field(min_length=1, max_length=50000)
    version: int | None = None


class DecideIn(BaseModel):
    approve: bool
    version: int | None = None


class ProjectIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    summary: str = Field(default="", max_length=5000)
    skills: list[str] = Field(default_factory=list, max_length=15)
    credit_offered: str = Field(min_length=1, max_length=1000)
    rights_confirmed: bool = False
    on_board: bool = False


class InterestIn(BaseModel):
    interested: bool


class TermsIn(BaseModel):
    terms: str = Field(min_length=1, max_length=2000)


class AcceptIn(BaseModel):
    accept: bool
    terms_version: int | None = None


@router.get("/interviews")
def my_interviews(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return iv.mine(db, p.user_id)


@router.post("/interviews")
def start(body: StartIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return iv.request(db, body.group_id, p.user_id, body.person_id)


@router.get("/interviews/{interview_id}")
def get_interview(interview_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return iv.view(db, interview_id, p.user_id)


@router.delete("/interviews/{interview_id}")
def delete_interview(interview_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return iv.delete(db, interview_id, p.user_id)


@router.put("/interviews/{interview_id}/ai")
def set_ai(interview_id: str, body: AiIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return iv.set_ai(db, interview_id, p.user_id, body.use_ai)


@router.put("/interviews/{interview_id}/saved")
def save(interview_id: str, body: SavedIn, p: Principal = Depends(require_human),
         db: Session = Depends(get_db)) -> dict:
    return iv.save(db, interview_id, p.user_id, body.turn, body.text)


@router.post("/interviews/{interview_id}/answer")
def answer(interview_id: str, body: AnswerIn, p: Principal = Depends(require_human),
           db: Session = Depends(get_db)) -> dict:
    return iv.answer(db, interview_id, p.user_id, body.text, body.turn)


@router.post("/interviews/{interview_id}/skip")
def skip(interview_id: str, body: SkipIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return iv.answer(db, interview_id, p.user_id, None, body.turn)


@router.put("/interviews/{interview_id}/turns/{n}")
def edit_answer(interview_id: str, n: int, body: EditAnswerIn, p: Principal = Depends(require_human),
                db: Session = Depends(get_db)) -> dict:
    return iv.edit_answer(db, interview_id, p.user_id, n, body.text)


@router.post("/interviews/{interview_id}/draft")
def draft(interview_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return doc.make_draft(db, interview_id, p.user_id)


@router.put("/interviews/{interview_id}/draft")
def edit_draft(interview_id: str, body: DraftIn, p: Principal = Depends(require_human),
               db: Session = Depends(get_db)) -> dict:
    return doc.edit_draft(db, interview_id, p.user_id, body.text, body.version)


@router.get("/interviews/{interview_id}/versions/{version}")
def get_version(interview_id: str, version: int, p: Principal = Depends(require_human),
                db: Session = Depends(get_db)) -> dict:
    return doc.version_text(db, interview_id, p.user_id, version)


@router.post("/interviews/{interview_id}/versions/{version}/restore")
def restore(interview_id: str, version: int, p: Principal = Depends(require_human),
            db: Session = Depends(get_db)) -> dict:
    return doc.restore(db, interview_id, p.user_id, version)


@router.post("/interviews/{interview_id}/decide")
def decide(interview_id: str, body: DecideIn, p: Principal = Depends(require_human),
           db: Session = Depends(get_db)) -> dict:
    return doc.decide(db, interview_id, p.user_id, body.approve, body.version)


@router.get("/groups/{group_id}/handovers")
def group_handovers(group_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return doc.group_handovers(db, group_id, p.user_id)


@router.delete("/groups/{group_id}/handovers/{interview_id}")
def withdraw(group_id: str, interview_id: str, p: Principal = Depends(require_human),
             db: Session = Depends(get_db)) -> dict:
    return doc.withdraw(db, group_id, interview_id, p.user_id)


@router.post("/groups/{group_id}/stalled")
def create_project(group_id: str, body: ProjectIn, p: Principal = Depends(require_adult_human),
                   db: Session = Depends(get_db)) -> dict:
    return st.create(db, group_id, p.user_id, body.title, body.summary, body.skills, body.credit_offered,
                     body.rights_confirmed, body.on_board)


@router.get("/groups/{group_id}/stalled")
def list_projects(group_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return st.list_for_group(db, group_id, p.user_id)


@router.post("/stalled/{project_id}/match")
def match(project_id: str, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    return st.find_matches(db, project_id, p.user_id)


@router.post("/stalled/{project_id}/close")
def close(project_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return st.close(db, project_id, p.user_id)


@router.post("/stalled/{project_id}/reopen")
def reopen(project_id: str, p: Principal = Depends(require_adult_human), db: Session = Depends(get_db)) -> dict:
    return st.reopen(db, project_id, p.user_id)


@router.post("/stalled/{project_id}/matches/{match_id}/terms")
def propose_terms(project_id: str, match_id: str, body: TermsIn, p: Principal = Depends(require_adult_human),
                  db: Session = Depends(get_db)) -> dict:
    return st.propose_terms(db, project_id, match_id, p.user_id, body.terms)


@router.post("/stalled/{project_id}/matches/{match_id}/decline")
def decline_match(project_id: str, match_id: str, p: Principal = Depends(require_human),
                  db: Session = Depends(get_db)) -> dict:
    return st.decline_match(db, project_id, match_id, p.user_id)


@router.get("/board")
def board(p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> list[dict]:
    return of.board(db, p.user_id)


@router.post("/board/{project_id}/offer")
def offer_to_finish(project_id: str, p: Principal = Depends(require_adult_human),
                    db: Session = Depends(get_db)) -> dict:
    return of.offer_to_finish(db, project_id, p.user_id)


@router.get("/offers")
def offers(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return of.my_offers(db, p.user_id)


@router.post("/offers/{match_id}/interest")
def interest(match_id: str, body: InterestIn, p: Principal = Depends(require_adult_human),
             db: Session = Depends(get_db)) -> dict:
    return of.express_interest(db, match_id, p.user_id, body.interested)


@router.post("/offers/{match_id}/accept")
def accept(match_id: str, body: AcceptIn, p: Principal = Depends(require_adult_human),
           db: Session = Depends(get_db)) -> dict:
    return of.answer_terms(db, match_id, p.user_id, body.accept, body.terms_version)
