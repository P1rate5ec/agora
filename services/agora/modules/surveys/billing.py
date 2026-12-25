"""The posting price: read it, charge it exactly once, refund it when an ad never went live."""
from __future__ import annotations

import os

from fastapi import HTTPException
from sqlalchemy.orm import Session

from agora.core import groups as cg
from agora.core import release
from agora.core.release_gate import FeatureUnavailable

from .models import Survey

OFF = "billing is not available yet"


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


def take_payment(db: Session, s: Survey, owner_id: str) -> dict | None:
    """Charge the payer's wallet. None when paid; otherwise a payment_required dict with a hosted checkout.
    The idempotency key is the survey, so one survey can never be charged twice."""
    amount = ad_price_minor() if s.sponsored else price_minor()
    s.price_minor, s.currency = amount, price_currency()
    if amount <= 0:
        s.paid = True
        return None
    try:
        from agora.modules.payments import api as pay
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=OFF) from exc
    if s.group_id:
        cg.require_group_admin(db, s.group_id, owner_id)
    try:  # payments switched off (launch list, activation gate): nothing is charged and nothing goes live
        kind, ref = ("group", s.group_id) if s.group_id else ("user", owner_id)
        wallet = pay.get_or_create_wallet(db, kind, ref, s.currency)
        s.payer_wallet_id = wallet["wallet_id"]
        if pay.charge_wallet(db, wallet["wallet_id"], amount, f"Survey posting: {s.id}", f"surveys:publish:{s.id}"):
            s.paid = True
            return None
        shortfall = amount - max(0, wallet["balance_minor"])
        checkout = pay.create_checkout(db, wallet["wallet_id"], owner_id, shortfall, "card")
    except FeatureUnavailable as exc:
        raise HTTPException(status_code=503, detail=OFF) from exc
    db.flush()
    return {"status": "payment_required", "survey_id": s.id,
            "message": "top up to publish; publish again once the payment clears",
            "price_minor": amount, "currency": s.currency, "shortfall_minor": shortfall,
            "checkout": {"checkout_id": checkout.get("checkout_id"), "url": checkout.get("url")}}


def refund(db: Session, s: Survey, why: str) -> bool:
    """Give the posting price back to the wallet that paid. False when nothing was charged.
    503 when it cannot be recorded: callers must then leave the survey as it is."""
    if not (s.paid and s.price_minor > 0 and s.payer_wallet_id):
        return False
    try:
        from agora.modules.payments import api as pay
        pay.credit_wallet(db, s.payer_wallet_id, s.price_minor, f"Refund: sponsored survey {s.id} {why}",
                          f"surveys:refund:{s.id}", source="refund")
    except (ImportError, FeatureUnavailable) as exc:
        raise HTTPException(status_code=503, detail="billing is not available: the refund cannot be recorded, "
                                                    "so nothing was changed") from exc
    s.paid = False
    return True
