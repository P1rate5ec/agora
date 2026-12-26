"""In-memory provider for tests and local dev. Webhooks are HMAC-SHA256 signed with a test secret."""
from __future__ import annotations

import hashlib
import hmac
import json

from agora.core.crypto import same_secret

from .base import CheckoutResult, WebhookError, WebhookEvent


class FakeProvider:
    name = "fake"

    def __init__(self, webhook_secret: str = "fake-webhook-secret") -> None:
        self.webhook_secret = webhook_secret
        self.checkouts: dict[str, dict] = {}
        self.refunds: list[dict] = []
        self.payouts: list[dict] = []

    def create_checkout(self, *, checkout_id: str, amount_minor: int, currency: str, description: str,
                        success_url: str, cancel_url: str, metadata: dict[str, str]) -> CheckoutResult:
        ref = f"fake_cs_{checkout_id}"
        self.checkouts[ref] = {"checkout_id": checkout_id, "amount_minor": amount_minor, "currency": currency,
                               "metadata": dict(metadata)}
        base = success_url.split("/payments/", 1)[0] if "/payments/" in success_url else "https://fake-pay.invalid"
        return CheckoutResult(provider_ref=ref, url=f"{base}/payments/practice/{ref}")  # the web app's practice page

    def expire_checkout(self, provider_ref: str) -> None:
        self.checkouts.setdefault(provider_ref, {"checkout_id": "", "amount_minor": 0, "currency": ""})["state"] = "expired"

    def sign(self, body: bytes) -> str:
        return hmac.new(self.webhook_secret.encode(), body, hashlib.sha256).hexdigest()

    def make_webhook(self, ref: str, kind: str = "paid", event_id: str | None = None) -> tuple[bytes, dict[str, str]]:
        """Build a signed webhook body as the fake provider would send it (tests)."""
        c = self.checkouts[ref]
        body = json.dumps({"id": event_id or f"evt_{kind}_{ref}", "kind": kind, "ref": ref,
                           "checkout_id": c["checkout_id"], "amount_minor": c["amount_minor"],
                           "currency": c["currency"]}).encode()
        return body, {"x-fake-signature": self.sign(body)}

    def parse_webhook(self, body: bytes, headers: dict[str, str]) -> WebhookEvent:
        sig = {k.lower(): v for k, v in headers.items()}.get("x-fake-signature", "")
        if not sig or not same_secret(sig, self.sign(body)):
            raise WebhookError("bad signature")
        try:
            data = json.loads(body)
        except ValueError as exc:
            raise WebhookError("bad body") from exc
        return WebhookEvent(kind=data.get("kind", "ignored"), provider_ref=data.get("ref", ""),
                            checkout_id=data.get("checkout_id", ""), amount_minor=data.get("amount_minor"),
                            currency=data.get("currency", ""), event_id=data.get("id", ""), raw_type=data.get("kind", ""),
                            payment_ref=data.get("payment_ref", ""), detail=data.get("detail", ""))

    def set_state(self, ref: str, state: str) -> None:
        """Tests: what the provider would answer for this checkout ("open" | "paid" | "expired")."""
        self.checkouts[ref]["state"] = state

    def retrieve_checkout(self, provider_ref: str) -> WebhookEvent | None:
        c = self.checkouts.get(provider_ref)
        if c is None or c.get("state", "open") not in ("paid", "expired"):
            return None
        return WebhookEvent(kind=c["state"], provider_ref=provider_ref, checkout_id=c["checkout_id"],
                            amount_minor=c.get("paid_minor", c["amount_minor"]), currency=c["currency"],
                            raw_type="retrieve", refunded_minor=c.get("refunded_minor", 0), hold=c.get("hold", ""))

    def refund(self, *, provider_ref: str, amount_minor: int | None = None, idempotency_key: str | None = None) -> str:
        for i, r in enumerate(self.refunds, 1):
            if idempotency_key and r["idempotency_key"] == idempotency_key:
                return f"fake_re_{i}"
        self.refunds.append({"ref": provider_ref, "amount_minor": amount_minor, "idempotency_key": idempotency_key})
        return f"fake_re_{len(self.refunds)}"

    def payout(self, *, amount_minor: int, currency: str, destination: str, memo: str, idempotency_key: str) -> str:
        self.payouts.append({"amount_minor": amount_minor, "currency": currency, "destination": destination,
                             "memo": memo, "idempotency_key": idempotency_key})
        return f"fake_po_{len(self.payouts)}"
