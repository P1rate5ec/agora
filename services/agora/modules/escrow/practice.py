"""The payment page of the stand-in card partner, so a card deal can be walked through on a screen in dev and test.

It exists only while BOTH hold: the server runs in dev or test, and the stand-in partner is the one in use. Anywhere
else every route here answers 404. The payment is not written by hand: the page signs the same message a partner
would send and hands it to the normal webhook code, so all its checks run."""
from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from agora.core.db import get_db
from agora.core.errors import Conflict, NotFound
from agora.core.ids import new_id
from agora.modules.account.api import AdultHuman

from . import dealcard, service, webhooks
from .base import get_deal
from .models import EscrowDeal
from .providers import FakeCardEscrow, get_card_provider

router = APIRouter()
DB = Annotated[Session, Depends(get_db)]


class PracticeIn(BaseModel):
    outcome: Literal["paid", "failed"]


def stand_in() -> FakeCardEscrow:
    from agora.core.config import get_settings

    if get_settings().env not in ("dev", "test"):
        raise NotFound("not found")
    try:
        prov = get_card_provider()
    except LookupError as exc:
        raise NotFound("not found") from exc
    if not isinstance(prov, FakeCardEscrow):
        raise NotFound("not found")
    return prov


def _deal(db: Session, deal_id: str, user_id: str) -> tuple[EscrowDeal, str]:
    """404 for everybody but the two sides, and for deals that never go to a card page."""
    deal = get_deal(db, deal_id)
    role = dealcard.viewer_role(db, deal, user_id)
    if role not in ("buyer", "seller") or deal.rail != "card" or deal.buyer_group_id:
        raise NotFound("deal not found")
    return deal, role


def page(db: Session, deal_id: str, user_id: str) -> dict[str, Any]:
    stand_in()
    deal, role = _deal(db, deal_id, user_id)
    return {"deal_id": deal.id, "title": deal.title, "amount_minor": deal.total_minor, "currency": deal.currency,
            "state": deal.state, "your_role": role, "payable": role == "buyer" and deal.state == "accepted" and bool(deal.hold_ref),
            "payout_ready": bool(deal.seller_account)}


def finish(db: Session, deal_id: str, user_id: str, outcome: str) -> dict[str, Any]:
    prov = stand_in()
    deal, role = _deal(db, deal_id, user_id)
    if role != "buyer":
        raise NotFound("deal not found")
    deal, _role = service.locked(db, deal_id, user_id, "buyer")
    if deal.state in ("funded", "in_progress") and outcome == "paid":
        return page(db, deal_id, user_id)  # pressed twice
    if deal.state != "accepted" or not deal.hold_ref:
        raise Conflict("this deal is not waiting for a card payment")
    paid = outcome == "paid"
    event = {"type": "funded" if paid else "funding_failed", "hold_ref": deal.hold_ref, "deal_id": deal.id,
             "event_id": f"practice:{deal.hold_ref}" if paid else new_id("practice")}
    if paid:  # the stand-in forgets its pages when the server restarts, so the message carries everything
        event.update(amount_minor=deal.total_minor, currency=deal.currency, account=deal.seller_account)
    body = json.dumps(event).encode()
    webhooks.card_webhook(db, body, prov.sign(body))
    return page(db, deal_id, user_id)


@router.get("/deals/{deal_id}/practice-payment")
def practice_page(deal_id: str, p: AdultHuman, db: DB) -> dict:
    """Dev and test only (404 elsewhere): what the stand-in partner's page shows to the buyer or the seller."""
    return page(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/practice-payment")
def practice_pay(deal_id: str, body: PracticeIn, p: AdultHuman, db: DB) -> dict:
    """Dev and test only (404 elsewhere): the buyer pretends to pay, or lets the payment fail. No money moves."""
    return finish(db, deal_id, p.user_id, body.outcome)
