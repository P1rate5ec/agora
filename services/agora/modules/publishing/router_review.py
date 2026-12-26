"""Publishing routes: finding and inviting reviewers, writing reviews, rounds, and the public page of a posted paper."""
from __future__ import annotations

from typing import Any

from fastapi import Depends
from pydantic import BaseModel, Field

from agora.core.auth import Principal
from agora.fieldlimits import CODE, ID, LINE, TEXT
from agora.modules.staffaudit import api as staffaudit

from . import clients, coi, doi, invitations, public, review, rounds, views
from .base import DB, Human, Me, router
from .common import authors_of, get_manuscript
from .models import PubInvitation
from .router import VersionIn


class InviteIn(BaseModel):
    reviewer_id: str = Field(max_length=ID)
    due_days: int = Field(21, ge=1, le=120)
    why: str = Field("", max_length=LINE)


class RespondIn(BaseModel):
    accept: bool
    anonymous: bool = False


class DraftIn(BaseModel):
    recommendation: str = Field("", max_length=CODE)
    summary: str = Field(default="", max_length=review.MAX_PART)
    strengths: str = Field(default="", max_length=review.MAX_PART)
    weaknesses: str = Field(default="", max_length=review.MAX_PART)
    comments: str = Field(default="", max_length=review.MAX_PART)


class ReviewIn(DraftIn):
    recommendation: str = Field(max_length=CODE)
    signed: bool = True
    orcid_credit: bool = False


class TextIn(BaseModel):
    text: str = Field(max_length=TEXT)


@router.get("/manuscripts/{ms_id}/reviewers/suggest")
def suggest(ms_id: str, p: Human, db: DB, limit: int = 10):
    return invitations.suggest_reviewers(db, get_manuscript(db, ms_id), p.user_id, min(max(limit, 1), 30))


@router.post("/manuscripts/{ms_id}/invitations", status_code=201)
def invite(ms_id: str, body: InviteIn, p: Human, db: DB):
    inv = invitations.invite(db, get_manuscript(db, ms_id), p.user_id, body.reviewer_id, body.due_days, body.why)
    return {"id": inv.id, "manuscript_id": inv.manuscript_id, "reviewer_id": body.reviewer_id}


@router.get("/manuscripts/{ms_id}/invitations")
def round_state(ms_id: str, p: Me, db: DB):
    """How the review round is going, without who answered what."""
    return invitations.round_view(db, get_manuscript(db, ms_id), p.user_id)


@router.delete("/manuscripts/{ms_id}/invitations/{reviewer_id}", status_code=204)
def withdraw_invitation(ms_id: str, reviewer_id: str, p: Human, db: DB) -> None:
    """Take back an unanswered invitation the caller sent. Always answers the same."""
    invitations.withdraw_invitation(db, get_manuscript(db, ms_id), p.user_id, reviewer_id)


@router.get("/manuscripts/{ms_id}/reviews")
def reviews(ms_id: str, p: Me, db: DB):
    return review.list_reviews(db, get_manuscript(db, ms_id), p.user_id)


@router.post("/reviews/{review_id}/responses", status_code=201)
def respond_review(review_id: str, body: TextIn, p: Human, db: DB):
    r = review.respond_to_review(db, review_id, p.user_id, body.text)
    return {"id": r.id, "review_id": r.review_id, "text": r.text}


@router.post("/manuscripts/{ms_id}/close-round")
def close_round(ms_id: str, p: Human, db: DB):
    ms = rounds.close_round(db, get_manuscript(db, ms_id), p.user_id)
    return views.manuscript_view(db, ms, viewer_id=p.user_id)


@router.post("/manuscripts/{ms_id}/revision", status_code=201)
def revision(ms_id: str, body: VersionIn, p: Human, db: DB):
    ms = rounds.start_revision(db, get_manuscript(db, ms_id), p.user_id, body.content, body.note)
    return views.manuscript_view(db, ms, viewer_id=p.user_id)


# ---- the reviewer ----

@router.get("/invitations/mine")
def my_invitations(p: Me, db: DB):
    return invitations.mine(db, p.user_id)


def _inv_view(db: DB, inv: PubInvitation) -> dict[str, Any]:
    return invitations.invitation_view(inv, get_manuscript(db, inv.manuscript_id).title)


@router.get("/invitations/{inv_id}")
def one_invitation(inv_id: str, p: Me, db: DB):
    """Everything the invited person needs to decide, to go on with a draft, or to look back at their review."""
    inv = invitations.own(db, inv_id, p.user_id)
    ms = get_manuscript(db, inv.manuscript_id)
    done = inv.status in ("accepted", "submitted")
    return {**_inv_view(db, inv), "why": inv.why, "abstract": ms.abstract, "keywords": ms.keywords, "doi": ms.doi,
            "authors": [a.name for a in authors_of(db, ms.id)], "draft": inv.draft,
            "round_open": inv.round == ms.round and ms.status in review.OPEN_FOR_REVIEWS, "doi_ready": doi.available(),
            "orcid_ready": clients.get_orcid() is not None,
            "reviews": review.list_reviews(db, ms, p.user_id) if done else []}


@router.post("/invitations/{inv_id}/respond")
def respond(inv_id: str, body: RespondIn, p: Human, db: DB):
    return _inv_view(db, invitations.respond(db, inv_id, p.user_id, body.accept, body.anonymous))


@router.get("/invitations/{inv_id}/manuscript")
def review_copy(inv_id: str, p: Me, db: DB):
    return invitations.review_copy(db, invitations.own(db, inv_id, p.user_id))


@router.put("/invitations/{inv_id}/draft", status_code=204)
def save_draft(inv_id: str, body: DraftIn, p: Human, db: DB) -> None:
    """Keep an unfinished review. Only the reviewer can read it."""
    invitations.save_draft(db, inv_id, p.user_id, body.model_dump())


@router.post("/invitations/{inv_id}/review", status_code=201)
def submit_review(inv_id: str, body: ReviewIn, p: Human, db: DB):
    r = review.submit(db, inv_id, p.user_id, body.recommendation, body.summary, body.strengths, body.weaknesses,
                      body.comments, body.signed, body.orcid_credit)
    return review.review_view(db, r, p.user_id)


# ---- public and staff ----

@router.get("/public/papers/{ms_id}")
def public_paper(ms_id: str, db: DB):
    """No sign-in: the landing page of a posted paper, its finished reviews and its journal articles."""
    return public.paper(db, ms_id)


@router.get("/admin/conflicts")
def conflict_log(db: DB, p: Principal = Depends(staffaudit.admin_human)):
    """Admin: refused invitations and recusals with the exact reason members are not told."""
    return staffaudit.audited(db, p, "publishing.conflicts_view", coi.staff_list(db), ("publishing_conflicts", None))
