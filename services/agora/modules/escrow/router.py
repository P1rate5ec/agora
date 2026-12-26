"""HTTP routes for the escrow flow. Money-affecting and signing steps require a human (no AI agents)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from agora.core.auth import Principal, get_principal, require_human
from agora.core.db import get_db
from agora.core.errors import BadRequest, NotFound
from agora.modules.account.api import Adult, AdultHuman
from agora.modules.staffaudit import api as staffaudit

from . import (
    api,
    arbiterdraw,
    case_routes,
    compliance,
    dealcard,
    fees,
    rules,
    service,
    settlement,
    staff_routes,
    staffqueue,
    terms,
    views,
)
from .schemas import (
    ArbiterDecisionIn,
    ArbiterIn,
    ArbiterRespondIn,
    CancelIn,
    CardIn,
    ChangesIn,
    CosignIn,
    DealIn,
    DeliverIn,
    FundIn,
    PayoutAddressIn,
    PubkeyIn,
    SellerAccountIn,
    SignIn,
    StrikeIn,
    TermsIn,
)
from .staff_routes import ResolutionIn, StaffReasonIn, commit_payouts, settled

router = APIRouter(prefix="/escrow", tags=["escrow"])
Human = Annotated[Principal, Depends(require_human)]
Anyone = Annotated[Principal, Depends(get_principal)]
DB = Annotated[Session, Depends(get_db)]

DISCLAIMER = ("Agora never holds or moves funds. Cards: payment on acceptance (the processor holds the money in the "
              "seller's own account; this is not escrow). Crypto: buyer, seller and the named arbiter hold the keys; "
              "Agora holds none. This is not legal, tax or financial advice.")


def _view(db: Session, deal_id: str, user_id: str) -> dict:
    deal = service.get_deal(db, deal_id)
    role = dealcard.viewer_role(db, deal, user_id)  # buyer, seller, the named arbiter or the drafting agent; else 404
    return {**views.deal_view(db, deal, user_id, role), "notice": DISCLAIMER}


@router.get("/options")
def options(p: Anyone) -> dict:
    """What a new deal can use here: currencies, fee, limits, defaults."""
    return api.options()


@router.post("/deals", response_model=None)
def create(body: DealIn, p: Adult, db: DB) -> dict | JSONResponse:
    """Humans create deals; an AI agent may only when passport.api.authorize_spend allows it."""
    fee = body.fee_bps if p.is_moderator else None  # only staff may override the configured fee
    ms = [m.model_dump() for m in body.milestones]
    try:
        out = api.create_deal(db, p.user_id, body.seller_id, body.title, ms, buyer_id=body.buyer_id,
                              buyer_group_id=body.buyer_group_id, description=body.description, purpose=body.purpose,
                              currency=body.currency, rail=body.rail, fee_bps=fee, network=body.network,
                              card=body.card, arbiter_id=body.arbiter_id, agent_id=p.user_id if p.is_agent else None)
    except dealcard.AgentNeedsHuman as exc:
        # still refused; returning (not raising) keeps the owner's pending approval and notification
        return JSONResponse(status_code=403, content={"detail": exc.detail, "needs_human": True,
                                                      "approval_id": exc.approval_id})
    if not p.is_agent:  # written by hand: the other side's list shows it once it is proposed
        deal = service.get_deal(db, out["id"])
        deal.meta = {**(deal.meta or {}), "own_draft": True}
        db.flush()
    return _view(db, out["id"], p.user_id)


@router.get("/deals")
def my_deals(p: Anyone, db: DB, limit: Annotated[int, Query(ge=1, le=500)] = 200,
             offset: Annotated[int, Query(ge=0)] = 0) -> list[dict]:
    """Your deals as buyer (also for a group you run), seller or named arbiter, newest activity first."""
    return views.deals_of(db, p.user_id, limit, offset)


@router.get("/fees")
def my_fees(p: Human, db: DB) -> dict:
    """Seller: Agora's fees on the caller's own accepted card deals: totals per currency and state, and every line."""
    return fees.mine(db, p.user_id)


@router.get("/deals/{deal_id}")
def get_deal(deal_id: str, p: Anyone, db: DB) -> dict:
    return _view(db, deal_id, p.user_id)


@router.get("/deals/{deal_id}/audit")
def audit(deal_id: str, p: Anyone, db: DB) -> list[dict]:
    deal = service.get_deal(db, deal_id)
    dealcard.viewer_role(db, deal, p.user_id)
    return views.audit(db, deal, p.user_id)


@router.get("/deals/{deal_id}/receipts")
def receipts(deal_id: str, p: Anyone, db: DB) -> list[dict]:
    """Every movement of the deal's money: paid in, paid out, sent back, failed."""
    deal = service.get_deal(db, deal_id)
    dealcard.viewer_role(db, deal, p.user_id)
    return views.receipts(db, deal)


@router.patch("/deals/{deal_id}/terms")
def change_terms(deal_id: str, body: TermsIn, p: AdultHuman, db: DB) -> dict:
    """Either side, before funding. Both signatures fall away and the exact differences are kept."""
    terms.revise(db, deal_id, p.user_id, body.model_dump(exclude_unset=True))
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/propose")
def propose(deal_id: str, p: AdultHuman, db: DB) -> dict:
    service.propose(db, deal_id, p.user_id)
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/sign")
def sign(deal_id: str, p: AdultHuman, db: DB, body: SignIn | None = None) -> dict:
    service.sign(db, deal_id, p.user_id, body.terms_digest if body else None)
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/pubkey")
def pubkey(deal_id: str, body: PubkeyIn, p: AdultHuman, db: DB) -> dict:
    service.set_pubkey(db, deal_id, p.user_id, body.pubkey, body.payout_address)
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/payout-address")
def payout_address(deal_id: str, body: PayoutAddressIn, p: AdultHuman, db: DB) -> dict:
    """Bitcoin: where your share or refund is paid to. Also after funding, while nothing waits for signatures."""
    service.set_payout_address(db, deal_id, p.user_id, body.payout_address)
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/seller-account")
def seller_account(deal_id: str, body: SellerAccountIn, p: AdultHuman, db: DB) -> dict:
    return service.onboard_seller(db, deal_id, p.user_id, body.country, body.return_url, body.refresh_url)


@router.post("/deals/{deal_id}/cancel")
def cancel(deal_id: str, p: AdultHuman, db: DB, body: CancelIn | None = None) -> dict:
    service.cancel(db, deal_id, p.user_id, body.reason if body else "")
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/fund")
def fund(deal_id: str, body: FundIn, p: AdultHuman, db: DB,
         idempotency_key: Annotated[str | None, Header()] = None, x_agora_client: Annotated[str | None, Header()] = None,
         user_agent: Annotated[str | None, Header(include_in_schema=False)] = None) -> dict:
    client = body.client or compliance.client_of(x_agora_client, user_agent)
    return service.fund(db, deal_id, p.user_id, client=client, idem_key=idempotency_key,
                        vote_id=body.vote_id)


@router.post("/deals/{deal_id}/check-funding")
def check_funding(deal_id: str, p: Anyone, db: DB) -> dict:
    service.check_chain_funding(db, deal_id, p.user_id)
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/start")
def start(deal_id: str, p: AdultHuman, db: DB) -> dict:
    service.start(db, deal_id, p.user_id)
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/milestones/{milestone_id}/deliver")
def deliver(deal_id: str, milestone_id: str, body: DeliverIn, p: AdultHuman,
            db: DB) -> dict:
    service.deliver(db, deal_id, milestone_id, p.user_id, body.file_hashes, body.seal_id, body.note)
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/milestones/{milestone_id}/approve")
def approve(deal_id: str, milestone_id: str, p: AdultHuman, db: DB,
            idempotency_key: Annotated[str | None, Header()] = None) -> dict:
    settlement.approve_release(db, deal_id, milestone_id, p.user_id, idempotency_key)
    commit_payouts(db)
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/milestones/{milestone_id}/request-changes")
def request_changes(deal_id: str, milestone_id: str, body: ChangesIn, p: AdultHuman, db: DB) -> dict:
    """The buyer sends a delivery back with what is missing (a limited number of times)."""
    service.request_changes(db, deal_id, milestone_id, p.user_id, body.note)
    return _view(db, deal_id, p.user_id)


@router.get("/deals/{deal_id}/milestones/{milestone_id}/psbt")
def psbt(deal_id: str, milestone_id: str, p: Human, db: DB) -> dict:
    return settlement.spend_for_signing(db, deal_id, milestone_id, p.user_id)


@router.post("/deals/{deal_id}/milestones/{milestone_id}/cosign")
def cosign(deal_id: str, milestone_id: str, p: AdultHuman, db: DB, body: CosignIn | None = None) -> dict:
    settlement.cosign(db, deal_id, milestone_id, p.user_id, body.psbt if body else None)
    return _view(db, deal_id, p.user_id)


@router.get("/disputes/mine")
def my_cases(p: AdultHuman, db: DB) -> list[dict]:
    """Open disputes staff named you to decide, with what you need to decide them."""
    return staffqueue.mediator_cases(db, p.user_id)


@router.post("/disputes/{dispute_id}/resolve")
def resolve(dispute_id: str, body: ResolutionIn, p: AdultHuman,
            db: DB) -> dict:
    out = settlement.resolve_local(db, dispute_id, p.user_id, p.is_moderator, body.buyer_bps, body.seller_bps)
    if p.is_moderator:
        staffaudit.audited(db, p, "escrow.resolve", out, ("escrow_dispute", dispute_id), body.reason)
    commit_payouts(db)
    return settled(db, out)


@router.post("/webhooks/card")
async def card_webhook(request: Request, db: DB,
                       x_signature: Annotated[str | None, Header()] = None,
                       stripe_signature: Annotated[str | None, Header()] = None) -> dict:
    from agora.core.config import get_settings

    from .providers import FakeCardEscrow, get_card_provider

    if isinstance(get_card_provider(), FakeCardEscrow) and get_settings().env not in ("dev", "test"):
        raise NotFound("not found")  # SEC-022: the fake card webhook is dev/test only
    body = await request.body()
    try:
        return await run_in_threadpool(service.card_webhook, db, body, x_signature or stripe_signature or "")
    except ValueError as exc:
        raise BadRequest("invalid webhook") from exc


# --- Deal Card, named arbiter, release rules -------------------------------------------------------
@router.get("/deals/{deal_id}/card")
def deal_card(deal_id: str, p: Anyone, db: DB) -> dict:
    return dealcard.build_card(db, deal_id, p.user_id)


@router.patch("/deals/{deal_id}/card")
def edit_card(deal_id: str, body: CardIn, p: AdultHuman, db: DB) -> dict:
    dealcard.update_card(db, deal_id, p.user_id, body.model_dump(exclude_none=True))
    return dealcard.build_card(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/arbiter")
def name_arbiter(deal_id: str, body: ArbiterIn, p: AdultHuman, db: DB) -> dict:
    dealcard.nominate_arbiter(db, deal_id, p.user_id, body.arbiter_id)
    return dealcard.build_card(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/arbiter/respond")
def arbiter_respond(deal_id: str, body: ArbiterRespondIn, p: AdultHuman, db: DB) -> dict:
    dealcard.respond_arbiter(db, deal_id, p.user_id, body.accept, body.pubkey)
    commit_payouts(db)  # an open payment page is closed at the partner now
    if not body.accept:  # a declined arbiter no longer sees the card
        return {"deal_id": deal_id, "your_role": None, "arbiter": {"user_id": p.user_id, "status": "declined"}}
    return dealcard.build_card(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/arbiter/decide")
def arbiter_decide(deal_id: str, body: ArbiterDecisionIn, p: AdultHuman, db: DB) -> dict:
    out = dealcard.decide(db, deal_id, p.user_id, body.outcome, body.buyer_bps)
    commit_payouts(db)
    return settled(db, out)


@router.post("/deals/{deal_id}/milestones/{milestone_id}/release-on-check")
def release_on_check(deal_id: str, milestone_id: str, p: AdultHuman, db: DB) -> dict:
    """Moves money (a passed check pays the seller): a human only, never an AI agent (review round 2, finding 6)."""
    rules.release_on_check(db, deal_id, milestone_id, p.user_id)
    commit_payouts(db)
    return _view(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/arbiter/draw")
def arbiter_draw(deal_id: str, p: AdultHuman, db: DB) -> dict:
    return {"candidates": arbiterdraw.propose_candidates(db, deal_id, p.user_id)}


@router.post("/deals/{deal_id}/arbiter/strike")
def arbiter_strike(deal_id: str, body: StrikeIn, p: AdultHuman, db: DB) -> dict:
    return arbiterdraw.strike(db, deal_id, p.user_id, body.candidate_id)


@router.get("/deals/{deal_id}/evidence-pack")
def evidence_pack(deal_id: str, p: Anyone, db: DB) -> dict:
    return arbiterdraw.evidence_pack(db, deal_id, p.user_id)


# --- group funding vote, payout retries, held funding (Kimi audit C2/C4/H11) ----------------------------------
@router.post("/deals/{deal_id}/funding-vote", status_code=201)
def funding_vote(deal_id: str, p: AdultHuman, db: DB) -> dict:
    """A buyer-group admin opens the group's `escrow_fund` vote on this deal's exact terms; fund with its id."""
    from . import fundingvote

    return fundingvote.propose_vote(db, deal_id, p.user_id)


@router.post("/deals/{deal_id}/milestones/{milestone_id}/retry-payout")
def retry_payout(deal_id: str, milestone_id: str, p: AdultHuman, db: DB, body: StaffReasonIn | None = None) -> dict:
    """A payout/refund the partner failed or the bank returned is sent again (same destination, new key)."""
    from . import payout

    staff = p.is_moderator and dealcard_role(db, deal_id, p.user_id) is None
    payout.retry(db, deal_id, milestone_id, p.user_id, is_moderator=p.is_moderator)
    if staff:
        staffaudit.record(db, p, "escrow.retry_payout", [], ("escrow_deal", deal_id), body.reason if body else "")
    commit_payouts(db)
    return api.deal_status(db, deal_id) if staff else _view(db, deal_id, p.user_id)


def dealcard_role(db: Session, deal_id: str, user_id: str) -> str | None:
    try:
        return dealcard.viewer_role(db, service.get_deal(db, deal_id), user_id)
    except NotFound:
        return None


router.include_router(staff_routes.router)
router.include_router(case_routes.router)
