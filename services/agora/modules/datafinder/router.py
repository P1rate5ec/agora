"""Routes for "Who Has This Data?". Catalogue and inbox routes check group membership; searchers see no names."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session

from agora.core.auth import (
    Principal,
    get_principal,
    require_adult_human,
    require_member_human,
)
from agora.core.db import get_db
from agora.fieldlimits import CODE
from agora.modules.staffaudit.api import staff_human

from . import cards as card_svc
from . import privacy
from . import search as search_svc
from . import service as svc

router = APIRouter(prefix="/datafinder", tags=["datafinder"])

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100_000)]


class CardIn(BaseModel):
    modality: str = Field(min_length=1, max_length=100)
    organism: str = Field(default="", max_length=100)
    size_bucket: str = Field(max_length=CODE)
    conditions: list[Annotated[str, StringConstraints(max_length=100)]] = Field(default_factory=list, max_length=10)
    share_conditions: bool = False
    access_terms: str = Field(max_length=CODE)
    rights_status: str = Field("unclear", max_length=CODE)


class SearchIn(BaseModel):
    text: str = Field(min_length=3, max_length=2000)
    modality: str | None = Field(default=None, max_length=100)
    organism: str | None = Field(default=None, max_length=100)


class RequestIn(BaseModel):
    message: str = Field(default="", max_length=2000)


class DecideIn(BaseModel):
    reveal: bool


class DealIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    amount_minor: int = Field(gt=0, le=1_000_000_00)
    currency: str = Field("USD", max_length=CODE, pattern=r"^[A-Za-z]{3}$")


@router.get("/config")
def config(p: Principal = Depends(get_principal)) -> dict:
    return {"deals": svc.deals_available(), "searches_per_day": search_svc.SEARCHES_PER_DAY,
            "answer_days": svc.ANSWER_DAYS}


@router.post("/groups/{group_id}/cards")
def add_card(group_id: str, body: CardIn, p: Principal = Depends(require_member_human),
             db: Session = Depends(get_db)) -> dict:
    return card_svc.add_card(db, group_id, p.user_id, body.modality, body.organism, body.size_bucket, body.conditions,
                             body.access_terms, body.rights_status, body.share_conditions)


@router.get("/groups/{group_id}/cards")
def cards(group_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> list[dict]:
    return card_svc.list_cards(db, group_id, p.user_id)


@router.delete("/cards/{card_id}")
def retire(card_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return card_svc.retire_card(db, card_id, p.user_id)


@router.post("/search")
def search(body: SearchIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return search_svc.search(db, p.user_id, body.text, body.modality, body.organism)


@router.post("/hits/{hit_id}/request")
def request(hit_id: str, body: RequestIn, p: Principal = Depends(require_member_human),
            db: Session = Depends(get_db)) -> dict:
    return svc.request(db, hit_id, p.user_id, body.message)


@router.get("/requests")
def my_requests(limit: Limit = 50, offset: Offset = 0, p: Principal = Depends(require_member_human),
                db: Session = Depends(get_db)) -> list[dict]:
    return svc.my_requests(db, p.user_id, limit, offset)


@router.post("/requests/{request_id}/withdraw")
def withdraw(request_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return svc.withdraw(db, request_id, p.user_id)


@router.get("/groups/{group_id}/requests")
def inbox(group_id: str, limit: Limit = 50, offset: Offset = 0, p: Principal = Depends(require_member_human),
          db: Session = Depends(get_db)) -> list[dict]:
    return svc.inbox(db, group_id, p.user_id, limit, offset)


@router.post("/requests/{request_id}/decide")
def decide(request_id: str, body: DecideIn, p: Principal = Depends(require_member_human),
           db: Session = Depends(get_db)) -> dict:
    return svc.decide(db, request_id, p.user_id, body.reveal)


@router.post("/requests/{request_id}/deal")
def deal(request_id: str, body: DealIn, p: Principal = Depends(require_adult_human),
         db: Session = Depends(get_db)) -> dict:
    return svc.propose_deal(db, request_id, p.user_id, body.title, body.amount_minor, body.currency.upper())


@router.get("/stats")
def stats(p: Principal = Depends(staff_human), db: Session = Depends(get_db)) -> dict:
    """Counts only."""
    return privacy.stats(db)
