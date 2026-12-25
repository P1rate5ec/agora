"""Community routes (`/v1/questions/communities/...` and staff review under `/v1/questions/staff/communities`).
Included by router.py before the `/{question_id}` routes so the paths never collide."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_member_human
from agora.core.db import get_db
from agora.modules.staffaudit import api as staffaudit

from . import communities as com
from . import community_bans as bans_mod
from . import listing
from .scripts import address_ok

router = APIRouter()
Member = Annotated[Principal, Depends(require_member_human)]
Staff = Annotated[Principal, Depends(staffaudit.staff_human)]
DB = Annotated[Session, Depends(get_db)]


class RequestIn(BaseModel):
    slug: str = Field(min_length=2, max_length=80)  # scripts.address_ok has the rules
    name: str = Field(min_length=3, max_length=80)
    description: str = Field(default="", max_length=500)
    rules: str = Field(default="", max_length=5000)
    fields: list[str] = Field(default_factory=list, max_length=3)

    @field_validator("slug")
    @classmethod
    def _long_enough(cls, v: str) -> str:
        if len(v) < 3 and not address_ok(v):  # two characters are a word in Chinese, Japanese and Korean
            raise ValueError("the address is too short")
        return v


class EditIn(BaseModel):
    name: str | None = Field(default=None, min_length=3, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    rules: str | None = Field(default=None, max_length=5000)
    fields: list[str] | None = Field(default=None, max_length=3)


class OnIn(BaseModel):
    on: bool = True


class AdminIn(BaseModel):
    user_id: str = Field(min_length=1, max_length=64)


class ModerateIn(BaseModel):
    kind: Literal["question", "post"]
    target_id: str = Field(min_length=1, max_length=64)
    removed: bool = True
    reason: str = Field(default="", max_length=200)


class BanIn(BaseModel):
    kind: Literal["question", "post"]
    target_id: str = Field(min_length=1, max_length=64)
    reason: str = Field(default="", max_length=300)


class ReviewIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=500)


class SuspendIn(BaseModel):
    on: bool = True
    note: str = Field(min_length=10, max_length=500)


def _staff(p: Principal) -> bool:
    return bool({"admin", "moderator"} & set(p.roles))


@router.get("/communities")
def communities(p: Member, db: DB) -> dict:
    return listing.communities(db, p.user_id)


@router.post("/communities", status_code=201)
def request_community(body: RequestIn, p: Member, db: DB) -> dict:
    c = com.request(db, p.user_id, body.slug, body.name, body.description, body.rules, body.fields)
    return com.full(db, c, p.user_id)


@router.get("/communities/{slug}")
def get_community(slug: str, p: Member, db: DB) -> dict:
    return com.full(db, com.require_visible(db, slug[:40], p.user_id, _staff(p)), p.user_id)


@router.patch("/communities/{slug}")
def edit_community(slug: str, body: EditIn, p: Member, db: DB) -> dict:
    c = com.edit(db, p.user_id, slug[:40], body.name, body.description, body.rules, body.fields)
    return com.full(db, c, p.user_id)


@router.put("/communities/{slug}/join")
def join_community(slug: str, body: OnIn, p: Member, db: DB) -> dict:
    return com.set_joined(db, p.user_id, slug[:40], body.on)


@router.post("/communities/{slug}/admins", status_code=201)
def add_admin(slug: str, body: AdminIn, p: Member, db: DB) -> dict:
    com.add_admin(db, p.user_id, slug[:40], body.user_id)
    return com.full(db, com.require_visible(db, slug[:40], p.user_id), p.user_id)


@router.delete("/communities/{slug}/admins/{user_id}")
def remove_admin(slug: str, user_id: str, p: Member, db: DB) -> dict:
    com.remove_admin(db, p.user_id, slug[:40], user_id[:64])
    return com.full(db, com.require_visible(db, slug[:40], p.user_id), p.user_id)


@router.post("/communities/{slug}/moderate")
def moderate(slug: str, body: ModerateIn, p: Member, db: DB) -> dict:
    out = com.moderate(db, p.user_id, slug[:40], body.kind, body.target_id, body.removed, body.reason)
    out.pop("author_id", None)  # admins never learn who wrote an anonymous post
    return out


@router.get("/communities/{slug}/bans")
def list_bans(slug: str, p: Member, db: DB) -> dict:
    return {"items": bans_mod.bans(db, p.user_id, slug[:40])}


@router.post("/communities/{slug}/bans", status_code=201)
def ban(slug: str, body: BanIn, p: Member, db: DB) -> dict:
    return bans_mod.ban(db, p.user_id, slug[:40], body.kind, body.target_id, body.reason)


@router.delete("/communities/{slug}/bans/{ban_id}", status_code=204)
def unban(slug: str, ban_id: str, p: Member, db: DB) -> None:
    bans_mod.unban(db, p.user_id, slug[:40], ban_id[:64])


# ---------------------------------------------------------------- staff: approval queue
@router.get("/staff/communities")
def staff_queue(p: Staff, db: DB,
                status: Literal["pending", "approved", "rejected", "suspended", "edits"] = Query("pending")) -> dict:
    return {"items": [com.staff_card(db, c) for c in com.queue(db, status)]}


@router.post("/staff/communities/{slug}/review")
def staff_review(slug: str, body: ReviewIn, p: Staff, db: DB) -> dict:
    c = com.review(db, p.user_id, slug[:40], body.approve, body.note)
    _audit(db, p, "questions.community_approve" if body.approve else "questions.community_reject", c, body.note)
    return com.staff_card(db, c)


@router.post("/staff/communities/{slug}/review-edit")
def staff_review_edit(slug: str, body: ReviewIn, p: Staff, db: DB) -> dict:
    """Accept or turn down an admin's change of name, description or rules (audit P2-8)."""
    c = com.review_edit(db, p.user_id, slug[:40], body.approve, body.note)
    _audit(db, p, "questions.community_edit_approve" if body.approve else "questions.community_edit_reject", c,
           body.note)
    return com.staff_card(db, c)


@router.post("/staff/communities/{slug}/suspend")
def staff_suspend(slug: str, body: SuspendIn, p: Staff, db: DB) -> dict:
    c = com.suspend(db, slug[:40], body.on, body.note, p.user_id)
    _audit(db, p, "questions.community_suspend" if body.on else "questions.community_unsuspend", c, body.note)
    return com.staff_card(db, c)


def _audit(db: Session, p: Principal, action: str, c, note: str) -> None:  # type: ignore[no-untyped-def]
    staffaudit.record(db, p, action, [c.created_by] if c.created_by else [], ("questions_community", c.id),
                      note or "community review")
