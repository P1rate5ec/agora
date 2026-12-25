"""Routes for Questions (`/v1/questions`). Every route needs a human member who passed the age check; AI agents
neither read nor write here at launch. Staff routes only remove or restore content (legal floor, one rule)."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_member_human
from agora.core.db import get_db
from agora.modules.staffaudit import api as staffaudit

from . import community_routes, listing, saves, views
from . import service as svc
from .rules import Viewer

router = APIRouter(prefix="/questions", tags=["questions"])
Member = Annotated[Principal, Depends(require_member_human)]
DB = Annotated[Session, Depends(get_db)]


class AskIn(BaseModel):
    title: str = Field(min_length=10, max_length=200)
    body: str = Field(default="", max_length=10000)
    fields: list[str] = Field(default_factory=list, max_length=3)
    tags: list[str] = Field(default_factory=list, max_length=5)
    audience: Literal["members", "connections", "group"] = "members"
    group_id: str | None = Field(default=None, max_length=64)
    anonymous: bool = False
    community: str | None = Field(default=None, max_length=40)


class EditQuestionIn(BaseModel):
    title: str | None = Field(default=None, min_length=10, max_length=200)
    body: str | None = Field(default=None, max_length=10000)
    fields: list[str] | None = Field(default=None, max_length=3)
    tags: list[str] | None = Field(default=None, max_length=5)


class PostIn(BaseModel):
    body: str = Field(min_length=1, max_length=10000)
    parent_id: str | None = Field(default=None, max_length=64)
    kind: Literal["answer", "reply"] = "answer"
    # Left out: anonymous if this member asked the question anonymously or already posted in the thread that way.
    anonymous: bool | None = None


class EditPostIn(BaseModel):
    body: str = Field(min_length=1, max_length=10000)


class VoteIn(BaseModel):
    value: Literal[-1, 0, 1]


class AcceptIn(BaseModel):
    post_id: str | None = Field(default=None, max_length=64)


class OnIn(BaseModel):
    on: bool = True


class ReportIn(BaseModel):
    reason: str = Field(min_length=2, max_length=64)
    details: str = Field(default="", max_length=2000)


class StaffIn(BaseModel):
    removed: bool = True
    reason: str = Field(min_length=10, max_length=200)


def _full(db: Session, user_id: str, question_id: str, sort: str = "best") -> dict:
    v = Viewer.load(db, user_id)
    return views.full(db, v, svc.visible_question(db, v, question_id), sort)


CommentSort = Literal["best", "top", "new", "old", "controversial"]


@router.get("")
def list_questions(p: Member, db: DB, scope: str = "all", sort: str = "hot", t: str = "all",
                   field: str = Query("", max_length=60), c: str = Query("", max_length=40),
                   tag: str = Query("", max_length=32), q: str = Query("", max_length=200),
                   group_id: str | None = Query(None, max_length=64), cursor: int = Query(0, ge=0, le=5000),
                   limit: int = Query(20, ge=1, le=50)) -> dict:
    return listing.list_questions(db, p.user_id, scope, sort, field, tag, q, group_id, cursor, limit, t, c)


@router.get("/topics")
def topics(p: Member, db: DB) -> dict:
    return listing.topics(db, p.user_id)


router.include_router(community_routes.router)  # before /{question_id} so /communities and /staff/... match first


@router.get("/similar")
def similar(p: Member, db: DB, title: str = Query("", max_length=200)) -> dict:
    return {"items": listing.similar(db, p.user_id, title)}


@router.post("", status_code=201)
def ask(body: AskIn, p: Member, db: DB) -> dict:
    q = svc.ask(db, p.user_id, body.title, body.body, body.fields, body.tags, body.audience, body.group_id,
                body.anonymous, body.community)
    return _full(db, p.user_id, q.id)


@router.get("/{question_id}")
def get_question(question_id: str, p: Member, db: DB, sort: CommentSort = "best") -> dict:
    return _full(db, p.user_id, question_id, sort)


@router.patch("/{question_id}")
def edit_question(question_id: str, body: EditQuestionIn, p: Member, db: DB) -> dict:
    svc.edit_question(db, p.user_id, question_id, body.title, body.body, body.fields, body.tags)
    return _full(db, p.user_id, question_id)


@router.delete("/{question_id}", status_code=204)
def delete_question(question_id: str, p: Member, db: DB) -> None:
    svc.delete_question(db, p.user_id, question_id)


@router.post("/{question_id}/close")
def close(question_id: str, body: OnIn, p: Member, db: DB) -> dict:
    svc.set_closed(db, p.user_id, question_id, body.on)
    return _full(db, p.user_id, question_id)


@router.post("/{question_id}/posts", status_code=201)
def write_post(question_id: str, body: PostIn, p: Member, db: DB) -> dict:
    post = svc.write_post(db, p.user_id, question_id, body.body, body.parent_id, body.kind, body.anonymous)
    out = _full(db, p.user_id, question_id)
    out["post_id"] = post.id
    return out


@router.patch("/posts/{post_id}")
def edit_post(post_id: str, body: EditPostIn, p: Member, db: DB) -> dict:
    post = svc.edit_post(db, p.user_id, post_id, body.body)
    return _full(db, p.user_id, post.question_id)


@router.delete("/posts/{post_id}", status_code=204)
def delete_post(post_id: str, p: Member, db: DB) -> None:
    svc.delete_post(db, p.user_id, post_id)


@router.put("/{question_id}/vote")
def vote_question(question_id: str, body: VoteIn, p: Member, db: DB) -> dict:
    return svc.vote(db, p.user_id, "question", question_id, body.value)


@router.put("/posts/{post_id}/vote")
def vote_post(post_id: str, body: VoteIn, p: Member, db: DB) -> dict:
    return svc.vote(db, p.user_id, "post", post_id, body.value)


@router.put("/{question_id}/accept")
def accept(question_id: str, body: AcceptIn, p: Member, db: DB) -> dict:
    svc.accept(db, p.user_id, question_id, body.post_id)
    return _full(db, p.user_id, question_id)


@router.put("/{question_id}/follow")
def follow(question_id: str, body: OnIn, p: Member, db: DB) -> dict:
    return {"question_id": question_id, "following": svc.follow(db, p.user_id, question_id, body.on)}


@router.put("/{question_id}/save")
def save(question_id: str, body: OnIn, p: Member, db: DB) -> dict:
    """Save for later (`{on: true}`) or unsave (`{on: false}`). Private: no count, the author is never told."""
    return {"question_id": question_id, "saved": saves.set_saved(db, p.user_id, question_id, body.on)}


@router.post("/{question_id}/report", status_code=201)
def report_question(question_id: str, body: ReportIn, p: Member, db: DB) -> dict:
    v = Viewer.load(db, p.user_id)
    svc.visible_question(db, v, question_id)
    from agora.modules.moderation import api as mod

    return {"report_id": mod.report(db, p.user_id, "question", question_id, body.reason, body.details)}


@router.post("/posts/{post_id}/report", status_code=201)
def report_post(post_id: str, body: ReportIn, p: Member, db: DB) -> dict:
    v = Viewer.load(db, p.user_id)
    svc.visible_post(db, v, post_id)
    from agora.modules.moderation import api as mod

    return {"report_id": mod.report(db, p.user_id, "question_post", post_id, body.reason, body.details)}


@router.post("/staff/{kind}/{target_id}")
def staff_remove(kind: Literal["question", "post"], target_id: str, body: StaffIn, db: DB,
                 p: Principal = Depends(staffaudit.staff_human)) -> dict:
    out = svc.staff_set_removed(db, kind, target_id, body.removed, body.reason)
    staffaudit.record(db, p, "questions.remove" if body.removed else "questions.restore", [out["author_id"]],
                      (f"questions_{kind}", target_id), body.reason)
    return out


@router.get("/staff/{kind}/{target_id}")
def staff_view(kind: Literal["question", "post"], target_id: str, db: DB,
               p: Principal = Depends(staffaudit.staff_human)) -> dict:
    """What a moderator needs to decide on a report: the text, its author and where it sits. Logged to staff audit."""
    out = svc.staff_view(db, kind, target_id)
    staffaudit.record(db, p, "questions.view", [out["author_id"]], (f"questions_{kind}", target_id), "report review")
    return out
