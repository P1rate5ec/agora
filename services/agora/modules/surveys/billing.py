"""The posting price: read it, charge it exactly once, refund it when an ad never went live.

Two ways to pay: from a wallet, or by card for exactly this survey (payments.api.pay_once). A card payment goes into the
survey's own transit wallet, is used to publish as soon as it is confirmed, and goes back to the card when the survey
cannot be published, is refused, or was paid another way."""
from __future__ import annotations

import logging
import os

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as cg
from agora.core import release
from agora.core.models import User
from agora.core.notify import notify
from agora.core.release_gate import FeatureUnavailable

from .models import Survey

log = logging.getLogger("agora.surveys")
OFF = "billing is not available yet"
PURPOSE = "surveys:"
REFUND_TEXT = {"": "", "wallet": "Your payment was refunded to the wallet that paid.",
               "card": "Your payment is on its way back to the card that paid. Banks can take a few days."}


def _price_env(name: str, default: int) -> int:
    """A price setting in whole minor units. A value that is not a whole number >= 0 is an operator mistake:
    posting is refused (503) instead of guessing a price or posting for free."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    if not raw.isdigit():
        raise HTTPException(status_code=503, detail=OFF)
    return int(raw)


def price_minor() -> int:
    """Price to post one Agora-wide survey, in minor units (default CAD 5.00)."""
    return _price_env("AGORA_SURVEYS_PRICE_MINOR", 500)


def ad_price_minor() -> int:
    """Price to post a survey-ad. Defaults to the survey price until a separate one is set."""
    return _price_env("AGORA_SURVEYS_AD_PRICE_MINOR", price_minor())


def price_currency() -> str:
    return os.environ.get("AGORA_SURVEYS_CURRENCY", "CAD")


def paid_available(db: Session) -> bool:
    """Whether a priced survey could be paid for right now (so screens can say so before asking)."""
    if not release.is_running("payments"):
        return False
    try:
        from agora.modules.payments import api as pay
        pay.require_payments_open(db)
    except (ImportError, HTTPException):
        return False
    return True


def card_available(db: Session) -> bool:
    """Whether a survey can be paid for directly by card on this server."""
    if not paid_available(db):
        return False
    from agora.modules.payments import api as pay
    return pay.card_available()


def _paid_by_card(s: Survey, order: dict | None) -> bool:
    return bool(order and order["wallet_id"] == s.payer_wallet_id)


def take_payment(db: Session, s: Survey, owner_id: str, how: str = "wallet", client: str | None = None,
                 user_agent: str | None = None) -> dict | None:
    """Charge the price. None when paid; otherwise a payment_required dict with a hosted checkout.
    The idempotency key is the survey, so one survey can never be charged twice."""
    amount = ad_price_minor() if s.sponsored else price_minor()
    currency = price_currency()
    if amount <= 0:
        s.price_minor, s.currency, s.paid = 0, currency, True
        return None
    try:
        from agora.modules.payments import api as pay
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=OFF) from exc
    if s.group_id:
        cg.require_group_admin(db, s.group_id, owner_id)
    memo, key, purpose = f"Survey posting: {s.id}", f"surveys:publish:{s.id}", PURPOSE + s.id
    try:  # payments switched off (launch list, activation gate): nothing is charged and nothing goes live
        # Paid by card already: that price stands, even if the list price changed while the person was paying.
        order = pay.order_available(db, purpose, s.currency) if s.price_minor > 0 else None
        if order and order["available_minor"] >= s.price_minor and \
                pay.charge_wallet(db, order["wallet_id"], s.price_minor, memo, key):
            s.payer_wallet_id, s.paid = order["wallet_id"], True
            return None
        s.price_minor, s.currency = amount, currency
        pay.require_web(client, user_agent)
        if how == "card":
            checkout = pay.pay_once(db, purpose, owner_id, amount, currency, "Agora survey posting")
            db.flush()
            return {"status": "payment_required", "survey_id": s.id, "pay": "card",
                    "message": "pay by card; the survey is published as soon as the payment is confirmed",
                    "price_minor": amount, "currency": currency, "shortfall_minor": amount,
                    "checkout": {"checkout_id": checkout.get("checkout_id"), "url": checkout.get("url")}}
        kind, ref = ("group", s.group_id) if s.group_id else ("user", owner_id)
        wallet = pay.get_or_create_wallet(db, kind, ref, s.currency)
        if pay.charge_wallet(db, wallet["wallet_id"], amount, memo, key):
            s.payer_wallet_id, s.paid = wallet["wallet_id"], True
            pay.close_order_pages(db, purpose)
            return None
        shortfall = amount - max(0, wallet["balance_minor"])
        checkout = pay.create_checkout(db, wallet["wallet_id"], owner_id, shortfall, "card")
    except FeatureUnavailable as exc:
        raise HTTPException(status_code=503, detail=OFF) from exc
    db.flush()
    return {"status": "payment_required", "survey_id": s.id, "pay": "wallet",
            "message": "top up to publish; publish again once the payment clears",
            "price_minor": amount, "currency": s.currency, "shortfall_minor": shortfall,
            "checkout": {"checkout_id": checkout.get("checkout_id"), "url": checkout.get("url")}}


def refund(db: Session, s: Survey, why: str) -> str:
    """Give the posting price back to what paid it: "wallet" | "card", or "" when nothing was charged.
    503 when it cannot be recorded: callers must then leave the survey as it is."""
    if not (s.paid and s.price_minor > 0 and s.payer_wallet_id):
        return ""
    try:
        from agora.modules.payments import api as pay
        by_card = _paid_by_card(s, pay.order_available(db, PURPOSE + s.id, s.currency))
        pay.credit_wallet(db, s.payer_wallet_id, s.price_minor, f"Refund: sponsored survey {s.id} {why}",
                          f"surveys:refund:{s.id}", source="refund")
        if by_card:
            pay.refund_order(db, PURPOSE + s.id)
    except (ImportError, FeatureUnavailable) as exc:
        raise HTTPException(status_code=503, detail="billing is not available: the refund cannot be recorded, "
                                                    "so nothing was changed") from exc
    s.paid = False
    return "card" if by_card else "wallet"


def return_unused(db: Session, s: Survey) -> None:
    """The survey goes away: close its open payment page and send a card payment that was never used back. Money that is
    missed here (payments paused or off) is sent back by payments itself a day later."""
    try:
        from agora.modules.payments import api as pay
        pay.refund_order(db, PURPOSE + s.id)
    except (ImportError, FeatureUnavailable):
        log.info("surveys: payments are off, nothing to send back for survey %s", s.id)


def waiting(db: Session, s: Survey) -> dict | None:
    """Owner: the card payment page that is still open for this draft."""
    if s.status != "draft" or s.price_minor <= 0:
        return None
    try:
        from agora.modules.payments import api as pay
        c = pay.order_pending(db, PURPOSE + s.id, s.owner_id)
    except (ImportError, FeatureUnavailable):
        return None
    return {"checkout_id": c["checkout_id"], "url": c["url"], "amount_minor": c["amount_minor"],
            "currency": c["currency"]} if c else None


def card_paid(db: Session, survey_id: str, payer_id: str) -> None:
    """`payments.order_paid`: publish the draft, or send the money back and say why. May be called more than once."""
    from agora.modules.payments import api as pay

    from . import service as svc

    purpose = PURPOSE + survey_id
    s = db.get(Survey, survey_id)
    if s is not None:  # same lock order as publish: the owner, then the survey
        db.execute(select(User.id).where(User.id == s.owner_id).with_for_update())
        s = db.get(Survey, survey_id, with_for_update=True, populate_existing=True)
    if s is None or s.status != "draft":  # deleted, or paid another way in the meantime
        pay.refund_order(db, purpose)
        return
    owner = db.get(User, s.owner_id)
    order = pay.order_available(db, purpose, s.currency)
    problem = ""
    if owner is None or owner.status != "active":
        problem = "the account is not active"
    elif s.price_minor <= 0 or not order or order["available_minor"] < s.price_minor:
        problem = "the price or the kind of survey changed before the payment arrived"
    if not problem:
        try:
            with db.begin_nested():
                out = svc.publish(db, survey_id, s.owner_id, "card")
        except HTTPException as exc:
            if exc.status_code >= 500:
                raise  # paused, or a dependency is down: payments offers the money again
            problem = str(exc.detail)
    if problem:
        if not pay.refund_order(db, purpose):
            return  # nothing left to send back: already told
        notify(db, s.owner_id, "surveys.payment_returned", "Your survey was not published",
               f"{s.title}: {problem}. {REFUND_TEXT['card']}", {"survey_id": s.id})
        return
    pay.refund_order(db, purpose)  # paid twice: the second payment goes back
    live = out["status"] == "live"
    notify(db, s.owner_id, "surveys.published", "Your survey is live" if live else "Your sponsored survey is being reviewed",
           f"{s.title}: your payment arrived.", {"survey_id": s.id})
