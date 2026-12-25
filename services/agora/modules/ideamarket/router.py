"""Idea Market routes. Ideas, teasers, prior art and expert scores are always on; matching, signing and the
Deal Card need AGORA_FLAG_IDEAMARKET=1 (off by default until a lawyer has reviewed the Idea Agreement)."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human
from agora.core.db import get_db
from agora.fieldlimits import CODE, HASH, ID, LINE, Name
from agora.modules.account.api import AdultHuman, MemberHuman

from . import leak, matches, service, terms, views
from .views import card, detail, flag_on, match_out


def _enabled() -> None:
    if not flag_on():
        raise HTTPException(status_code=404, detail="feature not enabled")


router = APIRouter(prefix="/ideamarket", tags=["ideamarket"])
Flag = Depends(_enabled)
Human = Annotated[Principal, Depends(require_human)]
Anyone = Annotated[Principal, Depends(get_principal)]
DB = Annotated[Session, Depends(get_db)]


class IdeaIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    teaser: str = Field(min_length=10, max_length=1000)
    full_text: str = Field(min_length=20, max_length=50_000)
    fields: list[Name] = Field(default_factory=list, max_length=12)
    terms: dict[str, Any] | None = None
    confirm_public_overlap: bool = False  # the owner read the leak warning and wants the passage public
    publish: bool = False  # default: private, only the owner knows of it
    acknowledge_disclosure: bool = False  # the owner read the note about patents; needed for anything public


class PublishIn(BaseModel):
    acknowledge_disclosure: bool = False


class IdeaPatch(BaseModel):
    title: str | None = Field(None, min_length=3, max_length=200)
    teaser: str | None = Field(None, min_length=10, max_length=1000)
    fields: list[Name] | None = Field(None, max_length=12)
    terms: dict[str, Any] | None = None
    confirm_public_overlap: bool = False
    acknowledge_disclosure: bool = False  # needed when words that others can read change


class ScoreIn(BaseModel):
    novelty: int = Field(ge=1, le=5)
    specificity: int = Field(ge=1, le=5)
    feasibility: int = Field(ge=1, le=5)
    note: str = Field(default="", max_length=1000)


class InterestIn(BaseModel):
    pitch: str = Field(min_length=1, max_length=4000)
    existing_work: str = Field(default="", max_length=20_000)  # accepted for compatibility, ignored (see /overlap)


class InviteIn(BaseModel):
    user_id: str = Field(max_length=ID)


class TermsIn(BaseModel):
    terms: dict[str, Any]


class SignIn(BaseModel):
    agreement_sha256: str = Field(default="", max_length=HASH)  # of the text on the signer's screen


class OverlapIn(BaseModel):
    existing_work: str = Field(min_length=1, max_length=20_000)  # used for the referee check only, not stored


class DealIn(BaseModel):
    amount_minor: int | None = Field(default=None, gt=0)  # optional: must equal the signed amount
    currency: str | None = Field(default=None, max_length=8)


class ReportIn(BaseModel):
    reason: str = Field(max_length=CODE)
    details: str = Field("", max_length=LINE)


class LeakIn(BaseModel):
    public: str = Field(max_length=4000)
    full_text: str = Field(max_length=50_000)


# --- ideas -------------------------------------------------------------------------------------------
@router.post("/ideas")
def create_idea(body: IdeaIn, p: AdultHuman, db: DB) -> dict:
    idea = service.create_idea(db, p.user_id, body.title, body.teaser, body.full_text, body.fields, body.terms,
                               body.confirm_public_overlap, body.publish, body.acknowledge_disclosure)
    return detail(db, idea, p.user_id)


@router.get("/ideas")
def list_ideas(p: Anyone, db: DB, field: Annotated[str | None, Query(max_length=100)] = None, mine: bool = False,
               q: Annotated[str, Query(max_length=200)] = "", for_me: bool = False,
               sort: Literal["new", "score"] = "new", cursor: Annotated[int, Query(ge=0, le=service.SCAN)] = 0,
               limit: Annotated[int, Query(ge=1, le=100)] = 50) -> dict:
    rows, more = service.list_ideas(db, p.user_id, field, mine, q, for_me, sort, cursor, limit)
    return {"items": views.cards(db, rows, p.user_id), "next_cursor": more, "notice": terms.NOTICE,
            "matching_enabled": flag_on()}


@router.get("/ideas/{idea_id}")
def get_idea(idea_id: str, p: Anyone, db: DB, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"  # may carry the sealed text
    return detail(db, service.get_idea(db, idea_id, p.user_id), p.user_id, p.is_agent)


@router.patch("/ideas/{idea_id}")
def edit_idea(idea_id: str, body: IdeaPatch, p: AdultHuman, db: DB) -> dict:
    """Owner: the public part and the terms for new builders. The sealed text never changes."""
    idea = service.edit_idea(db, idea_id, p.user_id, body.title, body.teaser, body.fields, body.terms,
                             body.confirm_public_overlap, body.acknowledge_disclosure)
    return detail(db, idea, p.user_id)


@router.post("/ideas/{idea_id}/withdraw")
def withdraw(idea_id: str, p: Human, db: DB) -> dict:
    return card(db, service.withdraw(db, idea_id, p.user_id), p.user_id)


@router.post("/ideas/{idea_id}/reopen")
def reopen(idea_id: str, p: AdultHuman, db: DB, body: PublishIn | None = None) -> dict:
    """Owner: back on the market after a withdrawal (public again: needs the acknowledgement) or a match."""
    return card(db, service.reopen(db, idea_id, p.user_id, bool(body and body.acknowledge_disclosure)), p.user_id)


@router.post("/ideas/{idea_id}/publish")
def publish(idea_id: str, body: PublishIn, p: AdultHuman, db: DB) -> dict:
    """Owner: show the public part (never the sealed text) to everyone."""
    return card(db, service.publish(db, idea_id, p.user_id, body.acknowledge_disclosure), p.user_id)


@router.post("/ideas/{idea_id}/report")
def report(idea_id: str, body: ReportIn, p: Human, db: DB) -> dict:
    idea = service.get_idea(db, idea_id, p.user_id)
    if idea.owner_id == p.user_id:
        raise HTTPException(status_code=400, detail="you cannot report your own idea")
    rid = service._moderation().report(db, p.user_id, "other", f"ideamarket:{idea.id}", body.reason,
                                       f"[Idea Market idea by {idea.owner_id}] {body.details}")
    return {"report_id": rid}


@router.post("/ideas/{idea_id}/prior-art")
def prior_art(idea_id: str, p: Human, db: DB) -> dict:
    idea = service.run_prior_art(db, idea_id, p.user_id)
    return {"id": idea.id, **(idea.prior_art or {}),
            "notice": "An automated similarity hint, not a prior-art or patentability search. " + terms.NOTICE}


# --- scores ------------------------------------------------------------------------------------------
@router.post("/ideas/{idea_id}/scores")
def score(idea_id: str, body: ScoreIn, p: MemberHuman, db: DB) -> dict:
    idea = service.add_score(db, idea_id, p.user_id, body.novelty, body.specificity, body.feasibility, body.note)
    return {"id": idea.id, "scores": service.aggregate(db, idea.id)}


@router.delete("/ideas/{idea_id}/scores")
def remove_score(idea_id: str, p: Human, db: DB) -> dict:
    """The caller's own score."""
    service.remove_score(db, idea_id, p.user_id)
    return {"removed": True}


@router.get("/ideas/{idea_id}/scores")
def scores_received(idea_id: str, p: Human, db: DB) -> dict:
    """Owner: every score with its note. Who gave it is not shown."""
    rows = service.scores_received(db, idea_id, p.user_id)
    idea = service.own_idea(db, idea_id, p.user_id)
    return {"items": [views.score_out(s, idea) for s in rows]}


@router.get("/scores/mine")
def scores_given(p: Human, db: DB) -> dict:
    return {"items": [{"idea": card(db, i, p.user_id), "score": views.score_out(s, i)}
                      for s, i in service.scores_given(db, p.user_id)]}


# --- matches -----------------------------------------------------------------------------------------
@router.get("/ideas/{idea_id}/builders", dependencies=[Flag])
def builders(idea_id: str, p: Human, db: DB) -> dict:
    """Owner: people who may fit, from public profiles and the public part of the idea."""
    return {"items": matches.suggest_builders(db, idea_id, p.user_id)}


@router.post("/ideas/{idea_id}/invite", dependencies=[Flag])
def invite(idea_id: str, body: InviteIn, p: AdultHuman, db: DB) -> dict:
    return match_out(db, matches.invite(db, idea_id, p.user_id, body.user_id), p.user_id)


@router.post("/ideas/{idea_id}/interest", dependencies=[Flag])
def interest(idea_id: str, body: InterestIn, p: AdultHuman, db: DB) -> dict:
    return match_out(db, matches.express_interest(db, idea_id, p.user_id, body.pitch), p.user_id)


@router.get("/matches", dependencies=[Flag])
def list_matches(p: Anyone, db: DB, mine: bool = True, idea_id: Annotated[str, Query(max_length=ID)] = "") -> dict:
    return {"items": [match_out(db, m, p.user_id) for m in matches.my_matches(db, p.user_id, idea_id)]}


@router.get("/matches/{match_id}", dependencies=[Flag])
def get_match(match_id: str, p: Anyone, db: DB) -> dict:
    return match_out(db, matches.get_match(db, match_id, p.user_id), p.user_id)


@router.post("/matches/{match_id}/accept", dependencies=[Flag])
def accept(match_id: str, p: AdultHuman, db: DB) -> dict:
    return match_out(db, matches.accept(db, match_id, p.user_id), p.user_id)


@router.post("/matches/{match_id}/decline", dependencies=[Flag])
def decline(match_id: str, p: Human, db: DB) -> dict:
    return match_out(db, matches.stop(db, match_id, p.user_id, "owner"), p.user_id)


@router.post("/matches/{match_id}/withdraw", dependencies=[Flag])
def withdraw_interest(match_id: str, p: Human, db: DB) -> dict:
    """Builder: step back (or say no to an invitation) before both have signed."""
    return match_out(db, matches.stop(db, match_id, p.user_id, "builder"), p.user_id)


@router.post("/matches/{match_id}/terms", dependencies=[Flag])
def change_terms(match_id: str, body: TermsIn, p: AdultHuman, db: DB) -> dict:
    """Either side, before both have signed. Voids the signatures given so far."""
    return match_out(db, matches.propose_terms(db, match_id, p.user_id, body.terms), p.user_id)


@router.post("/matches/{match_id}/sign", dependencies=[Flag])
def sign(match_id: str, p: AdultHuman, db: DB, body: SignIn | None = None) -> dict:
    return match_out(db, matches.sign(db, match_id, p.user_id, body.agreement_sha256 if body else ""), p.user_id)


@router.post("/matches/{match_id}/overlap", dependencies=[Flag])
def overlap(match_id: str, body: OverlapIn, p: AdultHuman, db: DB) -> dict:
    """Forgetful Referee overlap check; allowed only once both sides have signed."""
    return match_out(db, matches.run_overlap(db, match_id, p.user_id, body.existing_work), p.user_id)


@router.post("/matches/{match_id}/deal", dependencies=[Flag])
def deal(match_id: str, p: AdultHuman, db: DB, body: DealIn | None = None) -> dict:
    """Opens the Deal Card for the amount both signed."""
    m = matches.create_deal(db, match_id, p.user_id, body.amount_minor if body else None, body.currency if body else None)
    return match_out(db, m, p.user_id)


@router.post("/leak-check")
def leak_check(body: LeakIn, p: Human) -> dict:
    """Before posting: does the public part repeat words of the sealed text? Nothing is stored or logged."""
    return {"copied": leak.copied(body.public, body.full_text)}
