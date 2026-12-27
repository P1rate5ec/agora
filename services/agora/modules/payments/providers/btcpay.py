"""BTCPay Server adapter (crypto), Greenfield API. Never called by the default (offline) tests.

Webhook verification: header `BTCPay-Sig: sha256=<hex>`, HMAC-SHA256 of the raw body with the webhook secret.
Run against a real BTCPay Server 2.4.7 on regtest (tests/live/test_btcpay_regtest_live.py): invoice creation,
the InvoiceSettled webhook and its signature, invoice refund and store payout endpoints.

Amounts: BTCPay invoices take a decimal string in the invoice currency. We convert from integer minor units
with exact integer arithmetic (no floats). Supported exponents are listed in `CURRENCY_EXPONENT`.
"""
from __future__ import annotations

import hashlib
import hmac
import json

import httpx

from .base import CheckoutResult, WebhookError, WebhookEvent


def _ref_ok(ref: str) -> bool:
    """BTCPay invoice ids are letters and digits; anything else would change the path of the call."""
    plain = ref.replace("-", "").replace("_", "")
    return plain.isascii() and plain.isalnum()

CURRENCY_EXPONENT = {"USD": 2, "EUR": 2, "GBP": 2, "CHF": 2, "JPY": 0, "BTC": 8, "SATS": 0}


def minor_to_decimal(amount_minor: int, currency: str) -> str:
    exp = CURRENCY_EXPONENT.get(currency.upper(), 2)
    if exp == 0:
        return str(amount_minor)
    sign = "-" if amount_minor < 0 else ""
    whole, frac = divmod(abs(amount_minor), 10**exp)
    return f"{sign}{whole}.{frac:0{exp}d}"


def decimal_to_minor(value: str, currency: str) -> int:
    exp = CURRENCY_EXPONENT.get(currency.upper(), 2)
    s = str(value).strip()
    neg = s.startswith("-")
    s = s.lstrip("+-")
    whole, _, frac = s.partition(".")
    if not (whole or frac) or not (whole or "0").isdigit() or (frac and not frac.isdigit()):
        raise ValueError("bad decimal")
    if len(frac) > exp and frac[exp:].strip("0"):
        raise ValueError("more precision than the currency allows")
    frac = (frac + "0" * exp)[:exp]
    n = int(whole or "0") * 10**exp + (int(frac) if frac else 0)
    return -n if neg else n


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class BTCPayProvider:
    name = "btcpay"

    def __init__(self, base_url: str, api_key: str, store_id: str, webhook_secret: str,
                 client: httpx.Client | None = None) -> None:
        self._base = base_url.rstrip("/")
        self._key = api_key
        self.store_id = store_id
        self.webhook_secret = webhook_secret
        self._client = client

    def _post(self, path: str, payload: dict) -> dict:
        client = self._client or httpx.Client(timeout=20)
        try:
            r = client.post(f"{self._base}{path}", json=payload, headers={"Authorization": f"token {self._key}"})
            r.raise_for_status()
            return r.json()
        finally:
            if self._client is None:
                client.close()

    def _get(self, path: str, params: dict[str, str] | None = None) -> dict | list | None:
        client = self._client or httpx.Client(timeout=20)
        try:
            r = client.get(f"{self._base}{path}", params=params, headers={"Authorization": f"token {self._key}"})
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.json()
        finally:
            if self._client is None:
                client.close()

    def retrieve_checkout(self, provider_ref: str) -> WebhookEvent | None:
        """GET the invoice (audit C5). "Settled" -> paid; "Expired"/"Invalid" -> expired; else None.
        The amount is left out on purpose: the checkout's stored amount is the one credited (as for the webhook).
        An invoice stays "Settled" after a refund, so the store's refunds are looked up too (`_refund_hold`)."""
        if not _ref_ok(provider_ref):
            return None
        obj = self._get(f"/api/v1/stores/{self.store_id}/invoices/{provider_ref}")
        if not isinstance(obj, dict):
            return None
        meta = obj.get("metadata") or {}
        checkout_id = meta.get("agora_checkout_id") or meta.get("orderId", "")
        status = str(obj.get("status", ""))
        if status == "Settled":
            return WebhookEvent(kind="paid", provider_ref=provider_ref, checkout_id=checkout_id, raw_type="retrieve",
                                hold=self._refund_hold(provider_ref))
        if status in ("Expired", "Invalid"):
            return WebhookEvent(kind="expired", provider_ref=provider_ref, checkout_id=checkout_id, raw_type="retrieve")
        return None

    def _refund_hold(self, invoice_id: str) -> str:
        """Why a settled invoice must wait for staff, or "". BTCPay refunds an invoice by creating a pull payment named
        "Refund <invoice id>" (the API key needs `btcpay.store.canmanagepullpayments` to list them). It may be in
        another currency than the invoice and may be unclaimed, so its amount is never applied automatically."""
        try:
            pulls = self._get(f"/api/v1/stores/{self.store_id}/pull-payments", {"includeArchived": "true"})
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (401, 403):
                return "refund_state_unknown"  # the key may not look: do not guess
            raise
        if not isinstance(pulls, list):
            return "refund_state_unknown"
        if any(invoice_id in f"{p.get('name') or ''} {p.get('description') or ''}" for p in pulls):
            return "refunded_at_provider"
        return ""

    def _webhook_hold(self, ref: str) -> str:
        """`_refund_hold`, never raising: while BTCPay does not answer the payment waits (the reconcile job asks again)."""
        try:
            return self._refund_hold(ref) if _ref_ok(ref) else "refund_state_unknown"
        except (httpx.HTTPError, ValueError):
            return "refund_state_unknown"

    def create_checkout(self, *, checkout_id: str, amount_minor: int, currency: str, description: str,
                        success_url: str, cancel_url: str, metadata: dict[str, str]) -> CheckoutResult:
        payload = {
            "amount": minor_to_decimal(amount_minor, currency),
            "currency": currency.upper(),
            "metadata": {"orderId": checkout_id, "itemDesc": description, **metadata},
            "checkout": {"redirectURL": success_url},
        }
        res = self._post(f"/api/v1/stores/{self.store_id}/invoices", payload)
        return CheckoutResult(provider_ref=res["id"], url=res["checkoutLink"])

    def parse_webhook(self, body: bytes, headers: dict[str, str]) -> WebhookEvent:
        if not self.webhook_secret:
            raise WebhookError("webhook secret not configured")
        got = {k.lower(): v for k, v in headers.items()}.get("btcpay-sig", "")
        if not got or not hmac.compare_digest(got, sign(self.webhook_secret, body)):
            raise WebhookError("bad signature")
        try:
            data = json.loads(body)
            etype = data["type"]
        except (ValueError, KeyError, TypeError) as exc:
            raise WebhookError("bad body") from exc
        if data.get("storeId") and data["storeId"] != self.store_id:
            raise WebhookError("wrong store")
        meta = data.get("metadata") or {}
        ref = data.get("invoiceId", "")
        checkout_id = meta.get("agora_checkout_id") or meta.get("orderId", "")
        eid = data.get("deliveryId", "")
        if etype == "InvoiceSettled":
            # Amount is taken from our stored checkout (the settled webhook does not carry it reliably).
            # A redelivered webhook can arrive after a refund: the invoice is still "Settled" then.
            return WebhookEvent(kind="paid", provider_ref=ref, checkout_id=checkout_id, event_id=eid, raw_type=etype,
                                hold=self._webhook_hold(ref))
        if etype in ("InvoiceExpired", "InvoiceInvalid"):
            return WebhookEvent(kind="expired", provider_ref=ref, checkout_id=checkout_id, event_id=eid, raw_type=etype)
        return WebhookEvent(kind="ignored", provider_ref=ref, event_id=eid, raw_type=etype)

    def refund(self, *, provider_ref: str, amount_minor: int | None = None) -> str:
        """The whole invoice at today's rate, or exactly `amount_minor` in the invoice's own currency."""
        if not _ref_ok(provider_ref):
            raise ValueError("not a BTCPay invoice id")
        payload: dict = {"refundVariant": "CurrentRate"}
        if amount_minor is not None:
            if amount_minor <= 0:
                raise ValueError("a refund must be more than zero")
            currency = str(self._get(f"/api/v1/stores/{self.store_id}/invoices/{provider_ref}")["currency"])
            payload = {"refundVariant": "Custom", "customAmount": minor_to_decimal(amount_minor, currency),
                       "customCurrency": currency}
        res = self._post(f"/api/v1/stores/{self.store_id}/invoices/{provider_ref}/refund", payload)
        return res.get("id", "")

    def payout(self, *, amount_minor: int, currency: str, destination: str, memo: str, idempotency_key: str) -> str:
        payload = {"destination": destination, "amount": minor_to_decimal(amount_minor, currency),
                   "payoutMethodId": "BTC-CHAIN", "metadata": {"memo": memo[:200], "idempotencyKey": idempotency_key}}
        return self._post(f"/api/v1/stores/{self.store_id}/payouts", payload).get("id", "")
