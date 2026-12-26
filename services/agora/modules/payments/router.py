"""Payments routes: wallets, top-ups and provider webhooks. Plans and shares are in plan_routes.py, staff work in
staff_routes.py. Anything that pays uses require_adult_human; every route checks membership/ownership (access.py)."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from agora.core import groups
from agora.core.auth import Principal, get_principal, require_adult_human
from agora.core.db import get_db
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from . import checkout as co
from . import currencies, inbox, ledger, orders, plan_routes, staff_routes, statement
from .access import manageable, payable, viewable
from .checkout import NOT_CUSTODY
from .killswitch import payments_paused
from .ledger import POOL_OWNER_ID
from .models import Checkout, Wallet
from .providers import WebhookError, get_provider, method_mode
from .schemas import CheckoutIn, LowBalanceIn, SimulateIn
from .webonly import web_only

router = APIRouter(prefix="/payments", tags=["payments"])
# The routes themselves, not a nested router: checks that walk every route (age gates, module switch) must see them all.
router.routes.extend([*plan_routes.router.routes, *staff_routes.router.routes])
MODE_TEXT = {
    "simulated": "Practice payments: nothing is charged and no real money moves.",
    "test": "Test payments: the payment partner is in test mode, so no real money moves.",
    "live": "",
    "unavailable": "Top-ups are not set up on this server yet.",
}
RECHECK_AFTER = timedelta(seconds=20)


def _mode() -> dict:
    """The mode of the whole feature is the most serious one any method has: real money anywhere means "live"."""
    methods = [{"id": m, "mode": method_mode(m)} for m in ("card", "crypto")]
    found = {m["mode"] for m in methods}
    mode = next(m for m in ("live", "test", "simulated", "unavailable") if m in found)
    return {"mode": mode, "mode_text": MODE_TEXT[mode],
            "methods": [{**m, "available": m["mode"] != "unavailable", "mode_text": MODE_TEXT[m["mode"]]} for m in methods]}


@router.get("/config")
def config(db: Session = Depends(get_db), p: Principal = Depends(get_principal)) -> dict:
    """What the money screens need to know about this server: real or practice, paused, methods, limits, currencies."""
    paused = payments_paused(db)
    return {**_mode(), "paused": paused, "notice": NOT_CUSTODY, "max_topup_minor": currencies.MAX_TOPUP_MINOR,
            "currencies": [{"code": c, "exponent": currencies.EXPONENT[c], "min_topup_minor": currencies.min_topup(c),
                            "offered": c in currencies.OFFERED} for c in currencies.EXPONENT]}


def _view(db: Session, w: Wallet) -> dict:
    return {**ledger.wallet_dict(db, w), "notice": NOT_CUSTODY}


def _wallets(db: Session, kind: str, owner_id: str) -> list[dict]:
    """Every currency the owner has a wallet in; the USD one is made on first look."""
    ledger.get_or_create(db, kind, owner_id)
    rows = db.execute(select(Wallet).where(Wallet.owner_kind == kind, Wallet.owner_id == owner_id)).scalars().all()
    out = [_view(db, w) for w in rows]
    return sorted(out, key=lambda w: (w["balance_minor"] == 0, w["currency"] != "USD", w["currency"]))


@router.get("/groups/{group_id}/wallet")
def group_wallet(group_id: str, currency: str = Query("USD", max_length=8), db: Session = Depends(get_db),
                 p: Principal = Depends(get_principal)) -> dict:
    groups.require_member(db, group_id, p.user_id)
    return _view(db, ledger.get_or_create(db, "group", group_id, currencies.clean(currency)))


@router.get("/groups/{group_id}/wallets")
def group_wallets(group_id: str, db: Session = Depends(get_db), p: Principal = Depends(get_principal)) -> dict:
    """Every wallet of the group (one per currency), and what the caller may do with them."""
    m = groups.require_member(db, group_id, p.user_id)
    g = groups.get_group(db, group_id)
    return {"group_id": group_id, "group_name": g.name, "archived": g.status == "archived",
            "can_manage": m.role == "admin" and not p.is_agent,
            "changes_need_vote": plan_routes.charter_requires_vote(db, group_id),
            "wallets": _wallets(db, "group", group_id)}


@router.get("/me/wallet")
def my_wallet(currency: str = Query("USD", max_length=8), db: Session = Depends(get_db),
              p: Principal = Depends(get_principal)) -> dict:
    return _view(db, ledger.get_or_create(db, "user", p.user_id, currencies.clean(currency)))


@router.get("/me/wallets")
def my_wallets(db: Session = Depends(get_db), p: Principal = Depends(get_principal)) -> list[dict]:
    return _wallets(db, "user", p.user_id)


@router.get("/pool")
def pool(db: Session = Depends(get_db), p: Principal = Depends(get_principal)) -> dict:
    w = ledger.get_or_create(db, "pool", POOL_OWNER_ID)
    return {"wallet_id": w.id, "balance_minor": ledger.balance(db, w.id), "currency": w.currency, "notice": NOT_CUSTODY}


@router.get("/wallets/{wallet_id}/ledger")
def wallet_ledger(wallet_id: str, limit: int = 100, db: Session = Depends(get_db),
                  p: Principal = Depends(get_principal)) -> dict:
    w = viewable(db, wallet_id, p)
    return {"wallet": _view(db, w), "entries": ledger.history(db, w.id, limit)}


Kind = Literal["credit", "charge", "transfer", "refund", "chargeback"]


@router.get("/wallets/{wallet_id}/statement")
def wallet_statement(wallet_id: str, kind: Kind | None = None, direction: Literal["in", "out"] | None = None,
                     since: date | None = None, until: date | None = None, cursor: str | None = Query(None, max_length=64),
                     limit: int = 50, db: Session = Depends(get_db), p: Principal = Depends(get_principal)) -> dict:
    """Newest first, each entry with the balance after it. Days are UTC, both ends included."""
    w = viewable(db, wallet_id, p)
    return {"wallet": _view(db, w), **statement.page(db, w.id, kind, direction, since, until, cursor, limit)}


@router.get("/wallets/{wallet_id}/statement.csv")
def wallet_statement_csv(wallet_id: str, kind: Kind | None = None, direction: Literal["in", "out"] | None = None,
                         since: date | None = None, until: date | None = None, db: Session = Depends(get_db),
                         p: Principal = Depends(get_principal)) -> Response:
    w = viewable(db, wallet_id, p)
    return Response(statement.as_csv(db, w, kind, direction, since, until), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="agora-wallet-{w.currency.lower()}-{utcnow():%Y-%m-%d}.csv"',
        "Cache-Control": "no-store"})


@router.get("/wallets/{wallet_id}/topups")
def wallet_topups(wallet_id: str, limit: int = 50, db: Session = Depends(get_db),
                  p: Principal = Depends(get_principal)) -> list[dict]:
    w = db.get(Wallet, wallet_id)
    if w is not None and w.owner_kind == "pool" and w.owner_id == POOL_OWNER_ID:
        return statement.topups(db, w.id, p.user_id, limit, only_mine=True)  # one's own donations
    w = viewable(db, wallet_id, p)
    return statement.topups(db, w.id, p.user_id, limit)


@router.put("/wallets/{wallet_id}/low-balance")
def low_balance(wallet_id: str, body: LowBalanceIn, db: Session = Depends(get_db),
                p: Principal = Depends(require_adult_human)) -> dict:
    """Warn when the balance falls below this amount (0 turns the warning off)."""
    from .service import set_low_balance

    w = manageable(db, wallet_id, p)
    set_low_balance(db, w.id, body.threshold_minor, body.grace_days)
    return _view(db, w)


@router.post("/wallets/{wallet_id}/checkout", dependencies=[Depends(web_only)])
def wallet_checkout(wallet_id: str, body: CheckoutIn, db: Session = Depends(get_db),
                    p: Principal = Depends(require_adult_human)) -> dict:
    w = payable(db, wallet_id, p)
    if w.owner_kind == "group" and groups.get_group(db, w.owner_id).status == "archived":
        raise Conflict("this group is archived")
    if body.amount_minor < currencies.min_topup(w.currency):
        raise BadRequest(f"the smallest top-up is {currencies.format_minor(currencies.min_topup(w.currency), w.currency)}")
    co.limit_open_checkouts(db, p.user_id)
    return {**co.create_checkout(db, w.id, p.user_id, body.amount_minor, body.method), "notice": NOT_CUSTODY}


# ---- one checkout, for the person who started it

def _mine(db: Session, checkout_id: str, p: Principal, lock: bool = False) -> Checkout:
    q = select(Checkout).where(Checkout.id == checkout_id)
    c = db.execute(q.with_for_update() if lock else q).scalar_one_or_none()
    if c is None or c.payer_user_id != p.user_id:
        raise NotFound("checkout not found")
    return c


def _checkout_view(db: Session, c: Checkout, p: Principal) -> dict:
    w = ledger.get_wallet(db, c.wallet_id)
    return {**statement.topup_dict(c, p.user_id, bool(statement.held_checkouts(db, [c.id]))), "owner_kind": w.owner_kind,
            "group_id": w.owner_id if w.owner_kind == "group" else None, "mode": method_mode(c.method),
            "purpose": orders.purpose_of(w)}


@router.get("/checkouts/{checkout_id}")
def get_checkout(checkout_id: str, db: Session = Depends(get_db), p: Principal = Depends(get_principal)) -> dict:
    return _checkout_view(db, _mine(db, checkout_id, p), p)


@router.post("/checkouts/{checkout_id}/check")
def check_checkout(checkout_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_adult_human)) -> dict:
    """Ask the payment partner now, instead of waiting for its message (at most every 20 seconds)."""
    from . import reconcile

    c = _mine(db, checkout_id, p)
    last = c.reconciled_at
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=utcnow().tzinfo)
    if c.status == "pending" and (last is None or utcnow() - last >= RECHECK_AFTER):
        c.reconciled_at = utcnow()
        db.commit()  # durable, and no row lock held during the slow provider call
        try:
            reconcile.reconcile_one(db, c.id)
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=503, detail="The payment partner did not answer. Try again soon.") from exc
    db.refresh(c)
    return _checkout_view(db, c, p)


@router.post("/checkouts/{checkout_id}/cancel")
def cancel_checkout(checkout_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_adult_human)) -> dict:
    """Close an unpaid checkout at the partner. If it was paid in the meantime the partner refuses, and it is credited."""
    c = _mine(db, checkout_id, p)
    if c.status != "pending":
        raise Conflict("this payment is no longer open")
    try:
        get_provider(c.provider).expire_checkout(c.provider_ref)
    except (httpx.HTTPError, LookupError, ValueError, AttributeError) as exc:
        raise HTTPException(status_code=409, detail="The payment partner could not cancel this payment. It may just have "
                                                    "been paid: check again in a minute.") from exc
    c = _mine(db, checkout_id, p, lock=True)
    db.refresh(c)
    if c.status == "pending":
        c.status = "expired"
        db.flush()
    return _checkout_view(db, c, p)


def _dev_only() -> None:
    from agora.core.config import get_settings

    if get_settings().env not in ("dev", "test"):
        raise HTTPException(status_code=404, detail="Not Found")


@router.post("/checkouts/{checkout_id}/simulate")
def simulate_checkout(checkout_id: str, body: SimulateIn, db: Session = Depends(get_db),
                      p: Principal = Depends(require_adult_human)) -> dict:
    """The practice payment page (dev/test only, stand-in provider only): send the event the provider would send."""
    import json

    _dev_only()
    c = _mine(db, checkout_id, p)
    if c.provider != "fake":
        raise NotFound("checkout not found")
    fake = get_provider("fake")
    raw = json.dumps({"id": f"evt_{body.outcome}_{c.provider_ref}", "kind": body.outcome, "ref": c.provider_ref,
                      "checkout_id": c.id, "amount_minor": c.amount_minor, "currency": c.currency}).encode()
    _receive(db, "fake", raw, {"x-fake-signature": fake.sign(raw)})  # type: ignore[attr-defined]
    db.refresh(c)
    return _checkout_view(db, c, p)


# ---- provider webhooks

def _receive(db: Session, provider: str, body: bytes, headers: dict[str, str]):
    row = inbox.store(db, provider, body, headers)
    db.commit()  # audit C5: the verified event is durable before anything else happens (and before any 2xx)
    row = inbox.process(db, row.id)
    db.commit()  # commit the outcome before answering, so a 2xx is never sent for an unsaved result
    return row


@router.post("/webhooks/{provider}")
async def webhook(provider: Literal["fake", "stripe", "btcpay"], request: Request, db: Session = Depends(get_db)):
    from agora.core.config import get_settings

    if provider == "fake" and get_settings().env not in ("dev", "test"):
        return JSONResponse(status_code=404, content={"detail": "not found"})  # SEC-001: fake provider is dev/test only
    body = await request.body()
    try:
        row = await run_in_threadpool(_receive, db, provider, body, dict(request.headers))
    except WebhookError as exc:
        return JSONResponse(status_code=400, content={"detail": f"webhook rejected: {exc}"})
    code, content = inbox.response(row)
    return JSONResponse(status_code=code, content=content)
