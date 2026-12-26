"""Stripe adapter (cards). Written against the public Stripe REST API; never called by the default tests.

Verified in tests: webhook signature verification (scheme: header `Stripe-Signature: t=<ts>,v1=<hex>`,
HMAC-SHA256 over "<ts>.<raw body>" with the endpoint secret, 5-minute tolerance).
Request shapes (Checkout Sessions, Refunds, Transfers) accepted by stripe-mock (tests/live/test_stripe_mock_live.py);
NOT run against a real Stripe account.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time

import httpx

from agora.core.crypto import same_secret

from .base import CheckoutResult, WebhookError, WebhookEvent

TOLERANCE_SECONDS = 300
_PAID = {"checkout.session.completed", "checkout.session.async_payment_succeeded"}
_EXPIRED = {"checkout.session.expired", "checkout.session.async_payment_failed"}
_REFUNDED = {"charge.refunded"}
# Sent for every change of a refund; only "it did not arrive" matters here (charge.refunded reports the refund itself).
_REFUND_STATE = {"refund.failed", "refund.updated", "charge.refund.updated"}
_DISPUTE = {"charge.dispute.created": "dispute_open", "charge.dispute.funds_withdrawn": "dispute_debit",
            "charge.dispute.funds_reinstated": "dispute_credit", "charge.dispute.closed": "dispute_closed"}
_DISPUTE_KEPT = {"won", "warning_closed"}  # the only dispute outcomes that leave the whole payment with the merchant


def compute_signature(secret: str, timestamp: int, body: bytes) -> str:
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def verify_signature(secret: str, body: bytes, header: str, now: float | None = None,
                     tolerance: int = TOLERANCE_SECONDS) -> None:
    if not secret:
        raise WebhookError("webhook secret not configured")
    if not header:
        raise WebhookError("missing Stripe-Signature")
    ts: int | None = None
    sigs: list[str] = []
    for part in header.split(","):
        k, _, v = part.strip().partition("=")
        if k == "t":
            try:
                ts = int(v)
            except ValueError as exc:
                raise WebhookError("bad timestamp") from exc
        elif k == "v1":
            sigs.append(v)
    if ts is None or not sigs:
        raise WebhookError("malformed Stripe-Signature")
    expected = compute_signature(secret, ts, body)
    if not any(same_secret(s, expected) for s in sigs):
        raise WebhookError("bad signature")
    if abs((now if now is not None else time.time()) - ts) > tolerance:
        raise WebhookError("stale webhook")


def _payment_intent(obj: dict) -> str:
    """The PaymentIntent id of a session, charge or dispute (a string, or the object itself when expanded)."""
    pi = obj.get("payment_intent")
    if isinstance(pi, dict):
        pi = pi.get("id")
    return pi if isinstance(pi, str) else ""


class StripeProvider:
    name = "stripe"

    def __init__(self, secret_key: str, webhook_secret: str, api_base: str = "https://api.stripe.com",
                 client: httpx.Client | None = None) -> None:
        self._key = secret_key
        self.webhook_secret = webhook_secret
        self._base = api_base.rstrip("/")
        self._client = client

    def _post(self, path: str, data: dict[str, str], idempotency_key: str | None = None) -> dict:
        headers = {"Authorization": f"Bearer {self._key}"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        client = self._client or httpx.Client(timeout=20)
        try:
            r = client.post(f"{self._base}{path}", data=data, headers=headers)
            r.raise_for_status()
            return r.json()
        finally:
            if self._client is None:
                client.close()

    def _get(self, path: str, params: dict[str, str] | None = None) -> dict | None:
        client = self._client or httpx.Client(timeout=20)
        try:
            r = client.get(f"{self._base}{path}", params=params, headers={"Authorization": f"Bearer {self._key}"})
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.json()
        finally:
            if self._client is None:
                client.close()

    def retrieve_checkout(self, provider_ref: str) -> WebhookEvent | None:
        """GET /v1/checkout/sessions/{id} (audit C5). "complete" + paid -> paid; "expired" -> expired; else None.

        A session stays "complete"/"paid" after its money went back, so the PaymentIntent's latest charge is expanded in
        the same call (docs.stripe.com/expand) and its refunds and disputes are reported with the answer."""
        if not provider_ref.startswith("cs_") or not provider_ref.replace("_", "").isalnum():
            return None  # never build a path from anything that is not a Checkout Session id
        obj = self._get(f"/v1/checkout/sessions/{provider_ref}", {"expand[]": "payment_intent.latest_charge"})
        if not isinstance(obj, dict):
            return None
        checkout_id = obj.get("client_reference_id") or (obj.get("metadata") or {}).get("agora_checkout_id", "")
        if obj.get("status") == "complete" and obj.get("payment_status") in ("paid", "no_payment_required"):
            refunded, hold = self._money_returned(obj)
            return WebhookEvent(kind="paid", provider_ref=obj.get("id", provider_ref), checkout_id=checkout_id,
                                amount_minor=obj.get("amount_total"), currency=(obj.get("currency") or "").upper(),
                                raw_type="retrieve", refunded_minor=refunded, hold=hold,
                                payment_ref=_payment_intent(obj))
        if obj.get("status") == "expired":
            return WebhookEvent(kind="expired", provider_ref=obj.get("id", provider_ref), checkout_id=checkout_id,
                                raw_type="retrieve")
        return None

    def _money_returned(self, session: dict) -> tuple[int, str]:
        """(cumulative amount refunded, reason to hold for staff) for a paid session. Anything unclear is held.

        `amount_refunded` on the Charge is cumulative and covers partial refunds. `disputed` stays true after a dispute
        closes, so the disputes themselves say whether the payment was kept."""
        if session.get("payment_status") == "no_payment_required":
            return 0, ""
        intent = session.get("payment_intent")
        charge = intent.get("latest_charge") if isinstance(intent, dict) else None
        if not isinstance(charge, dict) or charge.get("status") != "succeeded" or not charge.get("id"):
            return 0, "refund_state_unknown"
        refunded = charge.get("amount_refunded")
        if type(refunded) is not int or refunded < 0:
            return 0, "refund_state_unknown"
        if refunded and charge.get("currency") != session.get("currency"):
            return 0, "refunded_at_provider"  # refunded in another currency than the top-up: never converted here
        if charge.get("refunded") is True and refunded == 0:
            return 0, "refund_state_unknown"
        if charge.get("disputed") is not False:
            found = self._get("/v1/disputes", {"charge": str(charge["id"]), "limit": "100"}) or {}
            disputes = found.get("data") or []
            if not disputes or found.get("has_more") or any(d.get("status") not in _DISPUTE_KEPT for d in disputes):
                return refunded, "disputed"
        return refunded, ""

    def create_checkout(self, *, checkout_id: str, amount_minor: int, currency: str, description: str,
                        success_url: str, cancel_url: str, metadata: dict[str, str]) -> CheckoutResult:
        data = {
            "mode": "payment",
            "client_reference_id": checkout_id,
            "success_url": success_url,
            "cancel_url": cancel_url,
            "line_items[0][quantity]": "1",
            "line_items[0][price_data][currency]": currency.lower(),
            "line_items[0][price_data][unit_amount]": str(amount_minor),
            "line_items[0][price_data][product_data][name]": description,
            "payment_intent_data[metadata][agora_checkout_id]": checkout_id,
        }
        for k, v in metadata.items():
            data[f"metadata[{k}]"] = v
        res = self._post("/v1/checkout/sessions", data, idempotency_key=f"agora-checkout-{checkout_id}")
        return CheckoutResult(provider_ref=res["id"], url=res["url"])

    def parse_webhook(self, body: bytes, headers: dict[str, str]) -> WebhookEvent:
        lower = {k.lower(): v for k, v in headers.items()}
        verify_signature(self.webhook_secret, body, lower.get("stripe-signature", ""))
        try:
            event = json.loads(body)
            obj = event["data"]["object"]
            etype = event["type"]
        except (ValueError, KeyError, TypeError) as exc:
            raise WebhookError("bad body") from exc
        meta = obj.get("metadata") or {}
        checkout_id = obj.get("client_reference_id") or meta.get("agora_checkout_id", "")
        if etype in _PAID:
            if obj.get("payment_status") not in ("paid", "no_payment_required"):
                return WebhookEvent(kind="ignored", raw_type=etype, event_id=event.get("id", ""))
            return WebhookEvent(kind="paid", provider_ref=obj.get("id", ""), checkout_id=checkout_id,
                                amount_minor=obj.get("amount_total"), currency=(obj.get("currency") or "").upper(),
                                event_id=event.get("id", ""), raw_type=etype, payment_ref=_payment_intent(obj))
        if etype in _EXPIRED:
            return WebhookEvent(kind="expired", provider_ref=obj.get("id", ""), checkout_id=checkout_id,
                                event_id=event.get("id", ""), raw_type=etype)
        if etype in _REFUNDED:
            # Charge objects carry the PaymentIntent's metadata only if copied; we set it at checkout creation.
            pi_meta = obj.get("metadata") or {}
            return WebhookEvent(kind="refunded", checkout_id=pi_meta.get("agora_checkout_id", ""),
                                amount_minor=obj.get("amount_refunded"), currency=(obj.get("currency") or "").upper(),
                                event_id=event.get("id", ""), raw_type=etype, payment_ref=_payment_intent(obj))
        if etype in _REFUND_STATE and obj.get("status") in ("failed", "canceled"):
            # One event id per refund: Stripe reports the same failure under several event types.
            return WebhookEvent(kind="refund_failed", payment_ref=_payment_intent(obj), amount_minor=obj.get("amount"),
                                currency=(obj.get("currency") or "").upper(), event_id=f"refund_failed:{obj.get('id', '')}",
                                raw_type=etype, detail=f"{obj.get('id', '')}:{obj.get('status', '')}"[:128])
        if etype in _DISPUTE:
            # The dispute carries its own (empty) metadata, so the checkout is found by its PaymentIntent.
            return WebhookEvent(kind=_DISPUTE[etype], checkout_id=meta.get("agora_checkout_id", ""),
                                payment_ref=_payment_intent(obj), amount_minor=obj.get("amount"),
                                currency=(obj.get("currency") or "").upper(), event_id=event.get("id", ""),
                                raw_type=etype, detail=f"{obj.get('id', '')}:{obj.get('status', '')}"[:128])
        return WebhookEvent(kind="ignored", raw_type=etype, event_id=event.get("id", ""))

    def expire_checkout(self, provider_ref: str) -> None:
        """POST /v1/checkout/sessions/{id}/expire: Stripe refuses (4xx) when the session is no longer open."""
        if not provider_ref.startswith("cs_") or not provider_ref.replace("_", "").isalnum():
            raise ValueError("bad session id")
        self._post(f"/v1/checkout/sessions/{provider_ref}/expire", {})

    def refund(self, *, provider_ref: str, amount_minor: int | None = None, idempotency_key: str | None = None) -> str:
        """POST /v1/refunds for a PaymentIntent. A Checkout Session id is resolved to its PaymentIntent first."""
        if provider_ref.startswith("cs_") and provider_ref.replace("_", "").isalnum():
            provider_ref = _payment_intent(self._get(f"/v1/checkout/sessions/{provider_ref}") or {})
        if not provider_ref.startswith("pi_"):
            raise ValueError("no payment to refund")
        data = {"payment_intent": provider_ref}
        if amount_minor is not None:
            data["amount"] = str(amount_minor)
        res = self._post("/v1/refunds", data, idempotency_key=idempotency_key)
        if res.get("status") in ("failed", "canceled"):
            raise ValueError("the refund was not accepted")
        return res["id"]

    def payout(self, *, amount_minor: int, currency: str, destination: str, memo: str, idempotency_key: str) -> str:
        """Stripe Connect transfer to a connected account (e.g. a partner's account). UNVERIFIED design:
        paying a VPS provider's invoice may instead be done by the platform's card; needs a human decision."""
        data = {"amount": str(amount_minor), "currency": currency.lower(), "destination": destination,
                "description": memo[:200]}
        return self._post("/v1/transfers", data, idempotency_key=idempotency_key)["id"]
