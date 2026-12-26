"""Stripe Connect adapter for "payment on acceptance" (cards). Deal money never touches Agora's balance.

Flow (COMPLIANCE.md design rule):
- Onboarding: the seller gets a connected account whose payouts are on a MANUAL schedule
  (`settings[payouts][schedule][interval]=manual`), plus a Stripe-hosted onboarding link (Stripe does KYC).
- Funding: a DIRECT charge. The PaymentIntent is created ON the seller's connected account
  (`Stripe-Account: acct_...` header), so the money lands in the seller's own Stripe balance. No transfer, no
  platform balance. The buyer pays on Stripe's hosted page (a Checkout Session on the seller's account).
- Agora's fee (fees.py): invoiced separately by default. With AGORA_ESCROW_CARD_FEE_MODE=application the charge carries
  `payment_intent_data[application_fee_amount]`, and money that goes back returns its exact part of the fee with
  `POST /v1/application_fees/{id}/refunds` (on the PLATFORM account). Shapes from Stripe's documentation
  (docs.stripe.com/connect/direct-charges, docs.stripe.com/api/fee_refunds/create): UNVERIFIED against Stripe.
- Release: a Payout on the seller's account (again with `Stripe-Account`) from the seller's balance to the
  seller's bank. Agora controls only WHEN this happens.
- Refund: a Refund of the PaymentIntent on the seller's account, back to the buyer's card.
- Webhooks: `Stripe-Signature` (t=, v1= HMAC-SHA256 over "t.body", 5-minute tolerance), Connect events carry
  the connected account id in `account`.

Request shapes were run against stripe-mock (Stripe's official OpenAPI-driven mock, no account, no key):
`tests/live/test_stripe_mock_live.py`. NOT run against Stripe itself: Stripe must approve this exact flow in
writing first ("Escrow services" is a restricted business), and the controller settings below (who pays
Stripe fees, who carries negative balances) are a business/legal decision (docs/NEEDS_HUMAN.md).

`transport(method, url, form, headers) -> dict` is injected; there is no default so nothing calls Stripe by
accident. `httpx_transport()` builds one for an explicitly given base URL and test key.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Callable
from typing import Any

import httpx

from agora.core.crypto import same_secret

Transport = Callable[[str, str, dict[str, Any], dict[str, str]], dict]
TOLERANCE_SECONDS = 300
MAX_LOOKUP_PAGES = 20
EVENT_KINDS = {"payment_intent.succeeded": "funded", "checkout.session.completed": "funded",
               "checkout.session.async_payment_succeeded": "funded", "charge.refunded": "refunded", "payout.paid": "released",
               "payout.failed": "release_failed", "payout.canceled": "release_failed",
               "payout.updated": "payout_updated", "refund.updated": "refund_updated",
               "refund.failed": "refund_updated", "charge.refund.updated": "refund_updated",
               "payment_intent.payment_failed": "funding_failed",
               "charge.dispute.created": "chargeback_opened", "charge.dispute.closed": "chargeback_closed"}
PAYOUT_STATUS = {"paid": "paid", "pending": "pending", "in_transit": "pending", "failed": "failed",
                 "canceled": "failed"}
REFUND_STATUS = {"succeeded": "paid", "pending": "pending", "requires_action": "pending", "failed": "failed",
                 "canceled": "failed"}


class StripeError(RuntimeError):
    def __init__(self, status: int, body: dict) -> None:
        err = body.get("error") or {}
        super().__init__(f"stripe {status}: {err.get('type', '')} {err.get('message', '')}".strip())
        self.status, self.body = status, body


def httpx_transport(api_key: str, client: httpx.Client | None = None) -> Transport:
    """A transport for an EXPLICIT key (tests: stripe-mock with a fake sk_test_ key). Never a default."""
    c = client or httpx.Client(timeout=20)

    def send(method: str, url: str, form: dict[str, Any], headers: dict[str, str]) -> dict:
        params = {k: str(v) for k, v in form.items()}
        body = {"params": params} if method == "GET" else {"data": params}  # GET: query string (list filters)
        r = c.request(method, url, headers={"Authorization": f"Bearer {api_key}", **headers}, **body)
        body = r.json() if r.content else {}
        if r.status_code >= 400:
            raise StripeError(r.status_code, body)
        return body

    return send


def compute_signature(secret: str, timestamp: int, body: bytes) -> str:
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def verify_signature(secret: str, body: bytes, header: str, now: float | None = None,
                     tolerance: int = TOLERANCE_SECONDS) -> None:
    """Raise ValueError unless one v1 signature matches and the timestamp is fresh (replay protection)."""
    if not secret:
        raise ValueError("webhook secret not configured")
    ts, sigs = None, []
    for part in (header or "").split(","):
        k, _, v = part.strip().partition("=")
        if k == "t" and v.isdigit():
            ts = int(v)
        elif k == "v1":
            sigs.append(v)
    if ts is None or not sigs:
        raise ValueError("malformed Stripe-Signature")
    expected = compute_signature(secret, ts, body)
    if not any(same_secret(s, expected) for s in sigs):
        raise ValueError("bad webhook signature")
    if abs((time.time() if now is None else now) - ts) > tolerance:
        raise ValueError("stale webhook")


def _id(v: Any) -> str | None:
    """An id, or the id of an expanded object."""
    v = v.get("id") if isinstance(v, dict) else v
    return v if isinstance(v, str) and v else None


class StripeConnectEscrow:
    name = "stripe_connect"

    def __init__(self, transport: Transport, webhook_secret: str = "", api_base: str = "https://api.stripe.com",
                 api_key_ref: str = "kms://stripe/secret") -> None:
        self._t = transport
        self._webhook_secret = webhook_secret
        self.api = api_base.rstrip("/") + "/v1"
        self.api_key_ref = api_key_ref  # a reference resolved by the transport's owner, never the key itself

    def _req(self, method: str, path: str, form: dict[str, Any], idem: str | None = None,
             account: str | None = None) -> dict:
        headers: dict[str, str] = {}
        if idem:
            headers["Idempotency-Key"] = idem
        if account:
            headers["Stripe-Account"] = account
        return self._t(method, f"{self.api}{path}", form, headers)

    @staticmethod
    def _need_account(account: str | None) -> str:
        if not account or not account.startswith("acct_"):
            raise ValueError("the seller has no connected payment account yet")
        return account

    # --- onboarding ---------------------------------------------------------------------------------
    def onboard_seller(self, user_id: str, email: str | None, country: str, return_url: str,
                       refresh_url: str, idempotency_key: str, account: str | None = None) -> dict:
        """Create (once) the seller's connected account with manual payouts, and a hosted onboarding link."""
        if not account:
            form = {"country": country.upper(), "metadata[agora_user_id]": user_id,
                    "controller[stripe_dashboard][type]": "express",
                    "controller[fees][payer]": "application",
                    "controller[losses][payments]": "application",
                    "controller[requirement_collection]": "stripe",
                    "capabilities[card_payments][requested]": "true",
                    "capabilities[transfers][requested]": "true",
                    "settings[payouts][schedule][interval]": "manual"}
            if email:
                form["email"] = email
            account = self._req("POST", "/accounts", form, idempotency_key)["id"]
        link = self._req("POST", "/account_links", {"account": account, "type": "account_onboarding",
                                                    "return_url": return_url, "refresh_url": refresh_url})
        return {"account": account, "onboarding_url": link.get("url")}

    def account_status(self, account: str) -> dict:
        a = self._req("GET", f"/accounts/{self._need_account(account)}", {})
        payouts = ((a.get("settings") or {}).get("payouts") or {}).get("schedule") or {}
        return {"account": a.get("id"), "charges_enabled": bool(a.get("charges_enabled")),
                "payouts_enabled": bool(a.get("payouts_enabled")), "payout_interval": payouts.get("interval")}

    # --- CardEscrowProvider -------------------------------------------------------------------------
    def create_hold(self, deal_id: str, amount_minor: int, currency: str, idempotency_key: str,
                    seller_account: str | None = None, *, fee_minor: int = 0, return_url: str | None = None) -> dict:
        """With `return_url`: a hosted page (Checkout Session, cards only), whose id is the ref until it is paid. Without:
        a PaymentIntent for a payment form of one's own."""
        acct = self._need_account(seller_account)
        if return_url is None:
            r = self._req("POST", "/payment_intents", {
                "amount": amount_minor, "currency": currency.lower(), "metadata[deal_id]": deal_id,
                "automatic_payment_methods[enabled]": "true", "description": f"Agora deal {deal_id}",
                **({"application_fee_amount": fee_minor} if fee_minor else {})}, idempotency_key, account=acct)
            return {"ref": r.get("id"), "client_secret": r.get("client_secret"), "status": r.get("status"),
                    "account": acct}
        form: dict[str, Any] = {
            "mode": "payment", "payment_method_types[0]": "card", "success_url": return_url, "cancel_url": return_url,
            "line_items[0][price_data][currency]": currency.lower(),
            "line_items[0][price_data][product_data][name]": f"Agora deal {deal_id}",
            "line_items[0][price_data][unit_amount]": amount_minor, "line_items[0][quantity]": 1,
            "metadata[deal_id]": deal_id, "payment_intent_data[metadata][deal_id]": deal_id,
            "payment_intent_data[metadata][agora_page]": "1"}  # its own events repeat what the session's say
        if fee_minor:
            form["payment_intent_data[application_fee_amount]"] = fee_minor
        r = self._req("POST", "/checkout/sessions", form, idempotency_key, account=acct)
        return {"ref": r.get("id"), "checkout_url": r.get("url"), "status": r.get("status"), "account": acct}

    def _object(self, hold_ref: str, seller_account: str | None) -> dict:
        kind = "checkout/sessions" if hold_ref.startswith("cs_") else "payment_intents"
        return self._req("GET", f"/{kind}/{hold_ref}", {}, account=self._need_account(seller_account))

    def get_hold(self, hold_ref: str, seller_account: str | None) -> dict:
        """The buyer comes back to an open payment: the same page or PaymentIntent, never a second one."""
        r = self._object(hold_ref, seller_account)
        return {"ref": r.get("id"), "client_secret": r.get("client_secret"), "checkout_url": r.get("url"),
                "status": r.get("status")}

    def hold_event(self, hold_ref: str, seller_account: str | None = None) -> dict | None:
        r = self._object(hold_ref, seller_account)
        page = hold_ref.startswith("cs_")
        if (r.get("payment_status") if page else r.get("status")) != ("paid" if page else "succeeded"):
            return None
        return {"type": "funded", "hold_ref": hold_ref, "payment_ref": _id(r.get("payment_intent")) if page else None,
                "deal_id": (r.get("metadata") or {}).get("deal_id"), "account": seller_account,
                "amount_minor": r.get("amount_total") if page else r.get("amount_received"),
                "currency": (r.get("currency") or "").upper() or None, "event_id": f"asked:{hold_ref}"}

    def _intent(self, hold_ref: str, account: str) -> str:
        """The payment behind a hosted page; refunds and fees belong to it."""
        if not hold_ref.startswith("cs_"):
            return hold_ref
        pi = _id(self._object(hold_ref, account).get("payment_intent"))
        if not pi:
            raise LookupError("nothing was paid on this page")
        return pi

    # --- the split-off fee (application mode) --------------------------------------------------------
    def _fee_id(self, hold_ref: str, account: str) -> str:
        r = self._req("GET", f"/payment_intents/{self._intent(hold_ref, account)}", {"expand[]": "latest_charge"},
                      account=account)
        fee = _id((r.get("latest_charge") or {}).get("application_fee"))
        if not fee:  # Stripe writes it a moment after the charge: the caller tries again
            raise LookupError("the partner shows no fee on this payment yet")
        return fee

    def refund_fee(self, hold_ref: str, amount_minor: int, idempotency_key: str,
                   seller_account: str | None = None) -> dict:
        """An exact amount, on the PLATFORM account (no Stripe-Account header): the fee is the platform's object."""
        fee = self._fee_id(hold_ref, self._need_account(seller_account))
        r = self._req("POST", f"/application_fees/{fee}/refunds",
                      {"amount": amount_minor, "metadata[agora_key]": idempotency_key}, idempotency_key)
        return {"ref": r.get("id"), "status": "paid" if r.get("id") else "failed"}

    def cancel_hold(self, hold_ref: str, seller_account: str | None) -> dict:
        """Close a payment that must not be made any more. Stripe refuses it once the payment succeeded."""
        path = f"/checkout/sessions/{hold_ref}/expire" if hold_ref.startswith("cs_") else \
            f"/payment_intents/{hold_ref}/cancel"
        return self._req("POST", path, {}, f"cancel:{hold_ref}",
                         account=self._need_account(seller_account))

    def release(self, hold_ref: str, seller_account: str, amount_minor: int, fee_minor: int,
                idempotency_key: str, currency: str = "usd") -> dict:
        """Pay `amount_minor` out of the seller's own balance. `fee_minor` is NOT deducted here: it is either invoiced
        separately (returned as `fee_to_invoice`) or was split off when the buyer paid (fees.py)."""
        acct = self._need_account(seller_account)
        r = self._req("POST", "/payouts", {"amount": amount_minor, "currency": currency.lower(),
                                           "metadata[hold_ref]": hold_ref, "metadata[agora_key]": idempotency_key,
                                           "description": f"Agora release {hold_ref}"[:200]},
                      idempotency_key, account=acct)
        # Kimi C4: creating a payout is NOT paying it. `status` is paid only when Stripe says the payout is paid;
        # pending/in_transit stay pending until a payout.paid webhook or a status poll confirms it.
        return {"ref": r.get("id"), "status": PAYOUT_STATUS.get(str(r.get("status")), "pending") if r.get("id")
                else "failed", "payout_status": r.get("status"), "fee_to_invoice": fee_minor}

    def payout_status(self, ref: str, seller_account: str | None) -> dict:
        r = self._req("GET", f"/payouts/{ref}", {}, account=self._need_account(seller_account))
        return {"ref": r.get("id"), "status": r.get("status"), "amount_minor": r.get("amount"),
                "currency": (r.get("currency") or "").upper() or None}

    def refund_status(self, ref: str, seller_account: str | None) -> dict:
        r = self._req("GET", f"/refunds/{ref}", {}, account=self._need_account(seller_account))
        return {"ref": r.get("id"), "status": r.get("status"), "amount_minor": r.get("amount"),
                "currency": (r.get("currency") or "").upper() or None}

    def refund(self, hold_ref: str, amount_minor: int, idempotency_key: str,
               seller_account: str | None = None) -> dict:
        acct = self._need_account(seller_account)
        r = self._req("POST", "/refunds", {"payment_intent": self._intent(hold_ref, acct), "amount": amount_minor,
                                           "metadata[agora_key]": idempotency_key},
                      idempotency_key, account=acct)
        return {"ref": r.get("id"), "status": REFUND_STATUS.get(str(r.get("status")), "pending"),
                "refund_status": r.get("status")}

    def find_by_key(self, op: str, idempotency_key: str, *, hold_ref: str, seller_account: str | None,
                    since: Any = None) -> dict | None:
        """The payout/refund this server key created, found with Stripe's LIST API filtered by our metadata
        (`metadata[agora_key]`, set on every payout/refund we create; payouts cannot be searched by metadata).
        Payouts: the connected account's payouts created since `since` (paged). Refunds: the payment intent's
        refunds. Used after an interrupted send, so a retry past Stripe's 24-hour idempotency window never pays
        twice. Request shape NOT run against Stripe or stripe-mock (unit-tested with a recorded transport)."""
        acct = self._need_account(seller_account)
        path, on = ("/refunds" if op == "refund" else "/payouts"), acct
        form: dict[str, Any] = {"limit": 100}
        if op == "fee_refund":
            path, on = f"/application_fees/{self._fee_id(hold_ref, acct)}/refunds", None
        elif op == "refund":
            form["payment_intent"] = self._intent(hold_ref, acct)
        elif since is not None:
            form["created[gte]"] = int(since.timestamp())
        for _page in range(MAX_LOOKUP_PAGES):
            page = self._req("GET", path, form, account=on)
            items = page.get("data") or []
            for obj in items:
                if (obj.get("metadata") or {}).get("agora_key") == idempotency_key:
                    if op == "fee_refund":
                        return {"ref": obj.get("id"), "status": "paid"}
                    raw = obj.get("status")
                    table = REFUND_STATUS if op == "refund" else PAYOUT_STATUS
                    out = {"ref": obj.get("id"), "status": table.get(str(raw), "pending")}
                    out["refund_status" if op == "refund" else "payout_status"] = raw
                    return out
            if not page.get("has_more") or not items:
                return None
            form = {**form, "starting_after": items[-1].get("id")}
        raise LookupError("too many partner objects to search; staff must check this payout by hand")

    def parse_webhook(self, body: bytes, signature: str) -> dict:
        verify_signature(self._webhook_secret, body, signature)
        try:
            evt = json.loads(body)
            obj = evt.get("data", {}).get("object", {})
        except (ValueError, AttributeError) as exc:
            raise ValueError("bad webhook body") from exc
        kind = EVENT_KINDS.get(evt.get("type"), evt.get("type"))
        if evt.get("type") == "account.updated" and obj.get("charges_enabled") and obj.get("payouts_enabled"):
            kind = "account_ready"
        meta = obj.get("metadata") or {}
        if obj.get("object") == "payment_intent" and meta.get("agora_page"):
            kind = "page_payment"  # the hosted page's own events speak for it
        if obj.get("object") == "checkout.session" and obj.get("payment_status") != "paid":
            kind = "page_unpaid"
        hold = _id(obj.get("payment_intent")) if obj.get("object") in ("charge", "dispute") else obj.get("id")
        if obj.get("object") == "payout":
            hold = (obj.get("metadata") or {}).get("hold_ref")
        # Kimi H11/C4: the partner object's own amount, currency and status travel with the event; escrow checks
        # them against the deal (funding) or the planned payout/refund. A payment intent reports amount_received.
        kind_of = obj.get("object")
        amount = obj.get({"payment_intent": "amount_received", "checkout.session": "amount_total"}.get(kind_of, "amount"))
        return {"type": kind, "hold_ref": hold, "deal_id": meta.get("deal_id"),
                "payment_ref": _id(obj.get("payment_intent")) if kind_of == "checkout.session" else None,
                "account": evt.get("account"), "event_id": evt.get("id"),
                "object_id": obj.get("id") if kind_of in ("payout", "refund", "dispute") else None,
                "status": obj.get("status"), "amount_minor": amount,
                "currency": (obj.get("currency") or "").upper() or None}
