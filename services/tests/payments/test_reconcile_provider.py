"""Kimi audit C5, second half: a webhook the provider NEVER delivered is repaired by asking the provider
(`payments.reconcile_checkouts`), through the same idempotent path as a real webhook. Also DEF-002: the stand-in
provider cannot be used to forge a payment outside dev/test."""
import json
from datetime import timedelta

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from agora.core.config import get_settings
from agora.core.ids import utcnow
from agora.modules.payments import api, ledger, providers, reconcile
from agora.modules.payments import checkout as co
from agora.modules.payments.models import Checkout, LedgerTransaction, WebhookInbox
from agora.modules.payments.providers import get_provider
from agora.modules.payments.providers.btcpay import BTCPayProvider
from agora.modules.payments.providers.stripe import StripeProvider


@pytest.fixture
def wallet(db, make_user):
    u = make_user("Payer")
    w = ledger.get_or_create(db, "user", u.id)
    db.commit()
    return u, w.id


def _checkout(db, wallet, amount=700, age=timedelta(minutes=30)):
    u, wid = wallet
    c = co.create_checkout(db, wid, u.id, amount, "card")
    row = db.get(Checkout, c["checkout_id"])
    row.created_at = utcnow() - age
    db.commit()
    return c, row.provider_ref


def _credits(db):
    db.expire_all()
    return db.execute(select(LedgerTransaction).where(LedgerTransaction.kind == "credit")).scalars().all()


def test_lost_paid_webhook_is_repaired_once(db, wallet):
    c, ref = _checkout(db, wallet)
    get_provider("fake").set_state(ref, "paid")
    out = reconcile.reconcile_pending(db)
    db.commit()
    assert out["checked"] == 1 and out.get("stored:processed") == 1
    assert api.wallet_balance(db, wallet[1]) == 700 and db.get(Checkout, c["checkout_id"]).status == "paid"
    # a second run, and the real webhook arriving late, post nothing more
    assert reconcile.reconcile_pending(db)["checked"] == 0
    assert reconcile.reconcile_one(db, c["checkout_id"]) == "skipped"
    db.commit()
    assert len(_credits(db)) == 1 and api.wallet_balance(db, wallet[1]) == 700


def test_late_real_webhook_after_reconcile_does_not_double_credit(db, wallet, client):
    _c, ref = _checkout(db, wallet)
    fake = get_provider("fake")
    fake.set_state(ref, "paid")
    reconcile.reconcile_pending(db)
    db.commit()
    body, headers = fake.make_webhook(ref)
    r = client.post("/v1/payments/webhooks/fake", content=body, headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "paid"
    assert len(_credits(db)) == 1 and api.wallet_balance(db, wallet[1]) == 700


def test_open_and_young_checkouts_are_left_alone(db, wallet):
    _c1, _ref_open = _checkout(db, wallet)  # provider still says open
    _c2, ref_young = _checkout(db, wallet, age=timedelta(minutes=1))
    get_provider("fake").set_state(ref_young, "paid")
    out = reconcile.reconcile_pending(db)
    db.commit()
    assert out == {"checked": 1, "open": 1}
    assert api.wallet_balance(db, wallet[1]) == 0 and not _credits(db)
    assert db.execute(select(WebhookInbox)).scalars().all() == []


def test_expired_at_provider_marks_expired_without_value(db, wallet):
    c, ref = _checkout(db, wallet)
    get_provider("fake").set_state(ref, "expired")
    reconcile.reconcile_pending(db)
    db.commit()
    db.expire_all()
    assert db.get(Checkout, c["checkout_id"]).status == "expired" and api.wallet_balance(db, wallet[1]) == 0


def test_amount_mismatch_from_provider_is_held_not_credited(db, wallet):
    c, ref = _checkout(db, wallet)
    fake = get_provider("fake")
    fake.set_state(ref, "paid")
    fake.checkouts[ref]["paid_minor"] = 1  # the provider says only 0.01 arrived
    out = reconcile.reconcile_pending(db)
    db.commit()
    assert out.get("stored:held") == 1
    assert api.wallet_balance(db, wallet[1]) == 0 and db.get(Checkout, c["checkout_id"]).status == "pending"


def test_provider_error_is_isolated_and_retried(db, wallet, monkeypatch):
    _c1, ref1 = _checkout(db, wallet, age=timedelta(minutes=40))
    _c2, ref2 = _checkout(db, wallet, age=timedelta(minutes=30))
    fake = get_provider("fake")
    fake.set_state(ref1, "paid")
    fake.set_state(ref2, "paid")
    real = fake.retrieve_checkout
    monkeypatch.setattr(fake, "retrieve_checkout", lambda ref: (_ for _ in ()).throw(httpx.ConnectError("down"))
                        if ref == ref1 else real(ref))
    out = reconcile.reconcile_pending(db)
    db.commit()
    assert out["checked"] == 2 and out.get("error") == 1 and out.get("stored:processed") == 1
    assert api.wallet_balance(db, wallet[1]) == 700
    monkeypatch.undo()
    assert reconcile.reconcile_pending(db).get("stored:processed") == 1  # next run repairs the first one
    db.commit()
    assert api.wallet_balance(db, wallet[1]) == 1400


def test_provider_answer_for_another_checkout_is_ignored(db, wallet, monkeypatch):
    c, ref = _checkout(db, wallet)
    fake = get_provider("fake")
    fake.set_state(ref, "paid")
    fake.checkouts[ref]["checkout_id"] = "someone-else"
    assert reconcile.reconcile_one(db, c["checkout_id"]) == "skipped"
    assert api.wallet_balance(db, wallet[1]) == 0


def test_job_is_registered():
    assert "payments.reconcile_checkouts" in [j[0] for j in api.PERIODIC_JOBS]


# ---- adapters (mocked HTTP only; never a real provider)

def _stripe(handler):
    return StripeProvider("sk_test_x", "whsec_x", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_stripe_retrieve_shapes():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers["authorization"]))
        sid = request.url.path.rsplit("/", 1)[-1]
        if sid == "cs_missing":
            return httpx.Response(404, json={"error": {}})
        states = {"cs_paid": ("complete", "paid"), "cs_unpaid": ("complete", "unpaid"), "cs_open": ("open", "unpaid"),
                  "cs_exp": ("expired", "unpaid")}
        st, pay = states[sid]
        return httpx.Response(200, json={"id": sid, "status": st, "payment_status": pay, "amount_total": 1234,
                                         "currency": "usd", "client_reference_id": "chk1"})

    p = _stripe(handler)
    ev = p.retrieve_checkout("cs_paid")
    assert (ev.kind, ev.checkout_id, ev.amount_minor, ev.currency) == ("paid", "chk1", 1234, "USD")
    assert p.retrieve_checkout("cs_exp").kind == "expired"
    assert p.retrieve_checkout("cs_open") is None and p.retrieve_checkout("cs_unpaid") is None
    assert p.retrieve_checkout("cs_missing") is None
    assert seen[0] == ("GET", "/v1/checkout/sessions/cs_paid", "Bearer sk_test_x")
    n = len(seen)
    assert p.retrieve_checkout("../v1/refunds") is None and p.retrieve_checkout("pi_123") is None
    assert len(seen) == n  # no request is built from something that is not a session id


def test_btcpay_retrieve_shapes():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "token k"
        if request.url.path == "/api/v1/stores/store1/pull-payments":
            return httpx.Response(200, json=[])  # no refunds
        assert "/stores/store1/invoices/" in request.url.path
        iid = request.url.path.rsplit("/", 1)[-1]
        if iid == "gone":
            return httpx.Response(404)
        status = {"inv1": "Settled", "inv2": "Expired", "inv3": "Invalid", "inv4": "Processing", "inv5": "New"}[iid]
        return httpx.Response(200, json={"id": iid, "status": status, "metadata": {"orderId": "chk9"}})

    p = BTCPayProvider("https://btcpay.invalid", "k", "store1", "s",
                       client=httpx.Client(transport=httpx.MockTransport(handler)))
    ev = p.retrieve_checkout("inv1")
    assert (ev.kind, ev.checkout_id, ev.amount_minor) == ("paid", "chk9", None)
    assert p.retrieve_checkout("inv2").kind == "expired" and p.retrieve_checkout("inv3").kind == "expired"
    assert p.retrieve_checkout("inv4") is None and p.retrieve_checkout("inv5") is None
    assert p.retrieve_checkout("gone") is None and p.retrieve_checkout("a/../b") is None


# ---- DEF-002: the stand-in cannot be used to forge a payment outside dev/test

@pytest.fixture
def production(monkeypatch):
    monkeypatch.setenv("AGORA_ENV", "production")
    get_settings.cache_clear()
    providers.set_provider("fake", None)
    yield
    monkeypatch.undo()
    get_settings.cache_clear()
    providers.set_provider("fake", None)


def test_def002_fake_secret_is_not_the_public_one_in_production(production):
    fake = get_provider("fake")
    assert fake.webhook_secret != providers.DEV_FAKE_SECRET and len(fake.webhook_secret) >= 32
    assert get_provider("fake").webhook_secret == fake.webhook_secret  # stable within the process


def test_def002_forged_paid_webhook_is_refused_in_production(db, wallet, client, production):
    import hashlib
    import hmac

    u, wid = wallet
    with pytest.raises(HTTPException) as refused:  # the stand-in opens no payment page there, not even by mistake
        co.create_checkout(db, wid, u.id, 500, "card")
    assert refused.value.status_code == 503
    old = Checkout(wallet_id=wid, payer_user_id=u.id, amount_minor=500, method="card", provider="fake", provider_ref="r1")
    db.add(old)
    db.commit()
    body = json.dumps({"id": "evt_forged", "kind": "paid", "ref": "r1", "checkout_id": old.id,
                       "amount_minor": 500, "currency": "USD"}).encode()
    sig = hmac.new(providers.DEV_FAKE_SECRET.encode(), body, hashlib.sha256).hexdigest()
    r = client.post("/v1/payments/webhooks/fake", content=body, headers={"x-fake-signature": sig})
    assert r.status_code == 404  # the route does not exist outside dev/test
    from agora.modules.payments import inbox
    from agora.modules.payments.providers import WebhookError

    with pytest.raises(WebhookError):  # and even past the route, the public secret signs nothing
        inbox.store(db, "fake", body, {"x-fake-signature": sig})
    assert api.wallet_balance(db, wid) == 0


def test_def002_dev_keeps_the_test_secret():
    providers.set_provider("fake", None)
    assert get_provider("fake").webhook_secret == providers.DEV_FAKE_SECRET
