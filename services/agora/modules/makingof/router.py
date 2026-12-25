"""The Making Of routes. Group members (and people who must approve); AI agents get 403 everywhere."""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.auth import Principal, require_member_human
from agora.core.db import get_db
from agora.fieldlimits import CODE, ID, ITEMS

from . import privacy, service, views
from .models import MakingofOptIn

router = APIRouter(prefix="/makingof", tags=["makingof"])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(require_member_human)]


class StoryIn(BaseModel):
    group_id: str = Field(max_length=ID)
    manuscript_id: str | None = Field(None, max_length=ID)
    subject_id: str | None = Field(None, max_length=ID)


class ClaimsIn(BaseModel):
    claims: list[dict[str, Any]] = Field(max_length=ITEMS)
    title: str | None = Field(None, max_length=300)
    version: str | None = Field(None, max_length=CODE)


class VersionIn(BaseModel):
    version: str = Field(max_length=CODE)  # the version the person read


class DeclineIn(BaseModel):
    note: str = Field("", max_length=300)


class OptIn(BaseModel):
    group_id: str = Field(max_length=ID)
    item_kind: str = Field(max_length=CODE)
    item_id: str = Field(max_length=ID)


@router.post("/stories", status_code=201)
def create(body: StoryIn, p: Me, db: DB):
    st = service.create(db, p.user_id, body.group_id, body.manuscript_id, body.subject_id, commit=db.commit)
    return views.view(db, st, p.user_id)


@router.get("/stories")
def list_stories(p: Me, db: DB, group_id: str | None = Query(None, max_length=ID)):
    if group_id:
        groups.require_member(db, group_id, p.user_id)
    return views.summaries(db, p.user_id, group_id)


@router.get("/stories/{story_id}")
def get_story(story_id: str, p: Me, db: DB):
    return views.view(db, service.get(db, story_id, p.user_id), p.user_id)


@router.get("/stories/{story_id}/timeline")
def export_timeline(story_id: str, p: Me, db: DB):
    """Plain timeline export (the cheap first version): evidence only, no narrative."""
    return views.view(db, service.get(db, story_id, p.user_id), p.user_id)["timeline"]


@router.put("/stories/{story_id}/claims")
def edit(story_id: str, body: ClaimsIn, p: Me, db: DB):
    st = service.edit(db, story_id, p.user_id, body.claims, body.title, body.version)
    return views.view(db, st, p.user_id)


@router.post("/stories/{story_id}/redraft")
def redraft(story_id: str, p: Me, db: DB):
    return views.view(db, service.redraft(db, story_id, p.user_id, commit=db.commit), p.user_id)


@router.post("/stories/{story_id}/approve")
def approve(story_id: str, body: VersionIn, p: Me, db: DB):
    return views.view(db, service.approve(db, story_id, p.user_id, body.version), p.user_id)


@router.post("/stories/{story_id}/decline")
def decline(story_id: str, body: DeclineIn, p: Me, db: DB):
    return views.view(db, service.decline(db, story_id, p.user_id, body.note), p.user_id)


@router.post("/stories/{story_id}/publish")
def publish(story_id: str, body: VersionIn, p: Me, db: DB):
    return views.view(db, service.publish(db, story_id, p.user_id, body.version), p.user_id)


@router.post("/stories/{story_id}/unpublish")
def unpublish(story_id: str, p: Me, db: DB):
    return views.view(db, service.unpublish(db, story_id, p.user_id), p.user_id)


@router.post("/stories/{story_id}/keep-private")
def keep_private(story_id: str, p: Me, db: DB):
    return views.view(db, service.keep_private(db, story_id, p.user_id), p.user_id)


@router.post("/stories/{story_id}/reopen")
def reopen(story_id: str, p: Me, db: DB):
    return views.view(db, service.reopen(db, story_id, p.user_id), p.user_id)


@router.delete("/stories/{story_id}")
def delete_story(story_id: str, p: Me, db: DB):
    service.delete_story(db, story_id, p.user_id)
    return {"deleted": True}


@router.get("/dead-ends")
def my_dead_ends(p: Me, db: DB):
    """The member's own dead ends, to choose from: only these can be offered to a story."""
    return privacy.my_dead_ends(db, p.user_id)


@router.put("/optins")
def opt_in(body: OptIn, p: Me, db: DB):
    r = privacy.opt_in(db, p.user_id, body.group_id, body.item_kind, body.item_id)
    return {"id": r.id, "item_kind": r.item_kind, "item_id": r.item_id, "group_id": r.group_id}


@router.post("/optins/revoke")
def opt_out(body: OptIn, p: Me, db: DB):
    return {"removed": privacy.opt_out(db, p.user_id, body.group_id, body.item_kind, body.item_id)}


@router.get("/optins")
def my_optins(p: Me, db: DB):
    rows = db.scalars(select(MakingofOptIn).where(MakingofOptIn.owner_id == p.user_id))
    return [{"item_kind": r.item_kind, "item_id": r.item_id, "group_id": r.group_id} for r in rows]
