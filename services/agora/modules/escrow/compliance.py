"""Configurable limits and compliance hooks. Placeholders until a payments lawyer and partner define them."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Forbidden

if TYPE_CHECKING:
    from .models import EscrowDeal

OPEN_STATES = ("proposed", "accepted", "funding_held", "funded", "in_progress", "disputed", "settling")


@dataclass
class EscrowConfig:
    fee_bps: int = 300  # 3% platform fee on released amounts
    max_deal_minor: int = 1_000_000  # 10,000.00 in the deal currency
    max_open_per_user_minor: int = 2_500_000
    kyc_threshold_minor: int = 300_000  # partner identity checks above this
    web_only_checkout: bool = True  # app-store rules: checkout happens on the web
    currencies: tuple[str, ...] = ("USD", "CAD", "EUR", "GBP", "BTC")
    networks: tuple[str, ...] = ("mainnet", "testnet", "regtest")
    default_network: str = "regtest"
    # Agora's escrow key: a KMS/HSM reference plus the PUBLIC key it controls. Placeholder values.
    agora_key_ref: str = "kms://agora/escrow/placeholder"
    agora_pubkey: str = "02f9308a019258c31049344f85f89d5229b531c845836f99b08601f113bce036f9"
    sanctioned_user_ids: set[str] = field(default_factory=set)
    # LEGACY, OFF: Agora's key as the third multisig key (wave-1 design). The locked design uses the named
    # arbiter's key and Agora holds none. Only wave-1 tests turn this on.
    legacy_agora_key: bool = False
    default_review_window_hours: int = 72  # buyer silent this long after delivery -> release to seller
    default_grace_hours: int = 48  # seller misses deadline + grace -> refund to buyer
    arbiter_days: int = 7  # an arbiter who has not decided this long after a dispute opened: staff may step in
    max_change_rounds: int = 3  # how often a buyer may send one delivery back before they approve or dispute
    max_proposals_per_day: int = 20  # one person's proposals to others
    # Platform fee output of crypto spends (an address of Agora's own revenue wallet; never a deal key).
    # Required by the real PSBT coordinator when a spend has a fee; None in dev/tests.
    btc_fee_address: str | None = None
    # How the fee of a card deal is collected (fees.py): "invoice" | "application". None: AGORA_ESCROW_CARD_FEE_MODE.
    card_fee_mode: str | None = None


_config = EscrowConfig()


def get_config() -> EscrowConfig:
    return _config


def set_config(cfg: EscrowConfig | None = None) -> None:
    global _config
    _config = cfg or EscrowConfig()


def card_fee_mode() -> str:
    """"application" only when an operator asks for exactly that; anything else is the invoice."""
    mode = _config.card_fee_mode or os.environ.get("AGORA_ESCROW_CARD_FEE_MODE", "")
    return "application" if mode.strip().lower() == "application" else "invoice"


def kyc_required(deal: EscrowDeal) -> bool:
    """Hook: larger deals need identity checks, done by the partner (Agora does not collect ID documents)."""
    return deal.total_minor >= _config.kyc_threshold_minor


def sanctions_clear(user_id: str | None) -> bool:
    """Placeholder for partner/OFAC screening. Real screening is the partner's job; see NEEDS_HUMAN."""
    return user_id not in _config.sanctioned_user_ids


def check_limits(db: Session, deal: EscrowDeal) -> None:
    from .models import EscrowDeal

    cfg = _config
    if deal.total_minor > cfg.max_deal_minor:
        raise BadRequest("this is more than one deal on Agora may be worth: make it smaller or split the work")
    for uid in {deal.buyer_id, deal.seller_id} - {None}:
        if not sanctions_clear(uid):
            raise Forbidden("this deal cannot proceed (compliance screening)")
        open_total = db.execute(
            select(func.coalesce(func.sum(EscrowDeal.total_minor), 0)).where(
                (EscrowDeal.buyer_id == uid) | (EscrowDeal.seller_id == uid),
                EscrowDeal.state.in_(OPEN_STATES), EscrowDeal.id != deal.id,
                # satoshis and cents are different sizes of number: each kind has its own running total
                EscrowDeal.currency == "BTC" if deal.currency == "BTC" else EscrowDeal.currency != "BTC")
        ).scalar_one()
        if int(open_total) + deal.total_minor > cfg.max_open_per_user_minor:
            raise BadRequest("this deal would exceed a participant's open escrow cap")


def client_of(header: str | None, user_agent: str | None) -> str | None:
    """Where a request comes from: the X-Agora-Client header, else "mobile" for the phone app's own User-Agent."""
    if not header and (user_agent or "").lower().startswith("zulipflutter"):  # mobile/lib/api/core.dart
        return "mobile"
    return header


def check_checkout_client(client: str | None) -> None:
    if _config.web_only_checkout and (client or "web").strip().lower() in ("ios", "android", "mobile"):
        raise Forbidden("escrow checkout is web-only; open this deal on the website to pay")
