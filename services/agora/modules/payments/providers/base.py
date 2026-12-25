"""Payment provider interface. Providers never move money in tests: the FakeProvider is the default."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


class WebhookError(Exception):
    """Signature missing/invalid, stale timestamp, or unparseable body."""


@dataclass
class CheckoutResult:
    provider_ref: str  # Stripe Checkout Session id / BTCPay invoice id
    url: str  # hosted checkout page; the web app redirects the payer here


@dataclass
class WebhookEvent:
    """Normalised webhook. kind: paid | expired | refunded | refund_failed (a refund that was accepted
    did not arrive; `detail` "<refund id>:<status>") | ignored, and for chargebacks
    dispute_open (opened, no money moved) | dispute_debit (the card network took the money) | dispute_credit (it gave it
    back) | dispute_closed. `detail` is "<dispute id>:<status>" for those, or "partially_paid" / "invalid" on expired."""

    kind: str
    provider_ref: str = ""
    checkout_id: str = ""  # our Checkout.id, echoed back via metadata / client_reference_id
    amount_minor: int | None = None
    currency: str = ""
    event_id: str = ""
    raw_type: str = ""
    payment_ref: str = ""  # the provider's own payment id (Stripe PaymentIntent)
    detail: str = ""
    # retrieve_checkout only, on a "paid" answer. refunded_minor: the CUMULATIVE amount already returned to the payer.
    refunded_minor: int = 0
    # retrieve_checkout only: why staff must decide instead of crediting: disputed | refunded_at_provider |
    # refund_state_unknown. "" when nothing stands in the way.
    hold: str = ""
    extra: dict = field(default_factory=dict)


class PaymentProvider(Protocol):
    name: str

    def create_checkout(self, *, checkout_id: str, amount_minor: int, currency: str, description: str,
                        success_url: str, cancel_url: str, metadata: dict[str, str]) -> CheckoutResult: ...

    def parse_webhook(self, body: bytes, headers: dict[str, str]) -> WebhookEvent:
        """Verify the signature over the RAW body, then normalise. Raises WebhookError."""
        ...

    def retrieve_checkout(self, provider_ref: str) -> WebhookEvent | None:
        """Ask the provider for the checkout's state NOW (audit C5 reconciliation). Returns a normalised "paid" or
        "expired" event, or None while the checkout is still open (or unknown to the provider). A "paid" answer also
        reports money that has since gone back: `refunded_minor`, or `hold` when it cannot be settled automatically."""
        ...

    def expire_checkout(self, provider_ref: str) -> None:
        """Close an unpaid checkout at the provider so nobody can pay it any more. Raises httpx.HTTPError when the
        provider refuses (for example because it was just paid)."""
        ...

    def refund(self, *, provider_ref: str, amount_minor: int | None = None, idempotency_key: str | None = None) -> str:
        """Send a payment back (`provider_ref`: the payment's or the checkout's id). The same key: the same refund."""
        ...

    def payout(self, *, amount_minor: int, currency: str, destination: str, memo: str, idempotency_key: str) -> str:
        """Pay an external bill (for example the VPS provider) from the custodian. Returns provider ref."""
        ...
