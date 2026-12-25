"""Routes for deals that do not simply run through: disputes, agreements to divide the money, Bitcoin payments.
Mounted by router.py. Same people, same rules: humans only, 404 for outsiders."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from agora.core.db import get_db
from agora.modules.account.api import AdultHuman

from . import agreement, dealcard, disputes, payout, service, settlement, spends, views
from .killswitch import require_payments_open
from .models import EscrowDeal
from .schemas import CosignIn, DisputeIn, OfferAnswerIn, OfferIn
from .staff_routes import commit_payouts

router = APIRouter()
DB = Annotated[Session, Depends(get_db)]


def _view(db: Session, deal_id: str, user_id: str) -> dict:
    deal = service.get_deal(db, deal_id)
    return views.deal_view(db, deal, user_id, dealcard.viewer_role(db, deal, user_id))


@router.post("/deals/{deal_id}/dispute")
def dispute(deal_id: str, body: DisputeIn, p: AdultHuman, db: DB) -> dict:
    return settlement.open_dispute(db, deal_id, p.user_id, body.statement, body.file_hashes)


@router.post("/deals/{deal_id}/dispute/notes")
def dispute_note(deal_id: str, body: DisputeIn, p: AdultHuman, db: DB) -> dict:
    """Either side adds to an open case: a statement and the fingerprints of files that back it."""
    disputes.add_note(db, deal_id, p.user_id, body.statement, body.file_hashes)
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/dispute/withdraw")
def dispute_withdraw(deal_id: str, p: AdultHuman, db: DB) -> dict:
    """The side that opened the dispute takes it back; time limits move by as long as it stood open."""
    disputes.withdraw_dispute(db, deal_id, p.user_id)
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/settlement")
def settlement_offer(deal_id: str, body: OfferIn, p: AdultHuman, db: DB) -> dict:
    """Offer the other side how to divide the money that is still open (10000 = all of it back to the buyer)."""
    agreement.propose_settlement(db, deal_id, p.user_id, body.buyer_bps, body.note)
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/settlement/accept")
def settlement_accept(deal_id: str, body: OfferAnswerIn, p: AdultHuman, db: DB) -> dict:
    agreement.accept_settlement(db, deal_id, p.user_id, body.offer_id)
    commit_payouts(db)
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/settlement/withdraw")
def settlement_withdraw(deal_id: str, p: AdultHuman, db: DB) -> dict:
    """Take your own offer back, or decline the other side's."""
    agreement.withdraw_settlement(db, deal_id, p.user_id)
    return _view(db, deal_id, p.user_id)


# --- Bitcoin payments out of the deal's address ----------------------------------------------------
def _locked(db: Session, deal_id: str, user_id: str) -> EscrowDeal:
    dealcard.viewer_role(db, service.get_deal(db, deal_id), user_id)
    deal = payout.lock_deal(db, deal_id)
    settlement._signing_role(db, deal, user_id)
    return deal


@router.post("/deals/{deal_id}/recover-deposit")
def recover_deposit(deal_id: str, p: AdultHuman, db: DB) -> dict:
    """Coins left at the address of a cancelled or finished deal: prepare their return to the buyer."""
    require_payments_open(db)
    spends.recover(db, _locked(db, deal_id, p.user_id), p.user_id)
    return _view(db, deal_id, p.user_id)


@router.get("/deals/{deal_id}/spends/{spend_id}")
def spend(deal_id: str, spend_id: str, p: AdultHuman, db: DB) -> dict:
    """One Bitcoin payment with the transaction (PSBT) to sign in your own wallet."""
    deal = service.get_deal(db, deal_id)
    dealcard.viewer_role(db, deal, p.user_id)
    return spends.describe(deal, spends.get(db, deal, spend_id), with_psbt=True)


@router.post("/deals/{deal_id}/spends/{spend_id}/sign")
def sign_spend(deal_id: str, spend_id: str, p: AdultHuman, db: DB, body: CosignIn | None = None) -> dict:
    require_payments_open(db)
    deal = _locked(db, deal_id, p.user_id)
    settlement.sign_spend(db, deal, spends.get(db, deal, spend_id), p.user_id, body.psbt if body else None)
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/spends/{spend_id}/rebuild")
def rebuild_spend(deal_id: str, spend_id: str, p: AdultHuman, db: DB) -> dict:
    """The same payment prepared afresh when the network refused it; everyone signs again."""
    require_payments_open(db)
    deal = _locked(db, deal_id, p.user_id)
    spends.rebuild(db, deal, spends.get(db, deal, spend_id), p.user_id)
    return _view(db, deal_id, p.user_id)
