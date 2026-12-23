"""Reconciliation: no checkout is starved by abandoned ones, and money that went back before Agora heard of the payment
is never left credited (refunds, partial refunds, disputes; Stripe and BTCPay)."""
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from agora.core.ids import utcnow
from agora.modules.payments import api, ledger, reconcile
from agora.modules.payments import checkout as co
from agora.modules.payments.models import Checkout, LedgerTransaction, WebhookInbox
from agora.modules.payments.providers import get_provider
from agora.modules.payments.providers.btcpay import BTCPayProvider
from agora.modules.payments.providers.stripe import StripeProvider
from tests.conftest import auth


@pytest.fixture
def wallet(db, make_user):
    u = make_user("Payer")
    w = ledger.get_or_create(db, "user", u.id)
    db.commit()
    return u, w.id


def _checkout(db, wallet, amount=700, age=timedelta(minutes=30), state="open", **answer):
    u, wid = wallet
    c = co.create_checkout(db, wid, u.id, amount, "card")
    row = db.get(Checkout, c["checkout_id"])
    row.created_at = utcnow() - age
    db.commit()
    get_provider("fake").checkouts[row.provider_ref].update(state=state, **answer)
    return row.id, row.provider_ref


def _inbox(db):
    db.expire_all()
    return {r.kind: r for r in db.execute(select(WebhookInbox)).scalars()}


def _run(db):
    out = reconcile.reconcile_pending(db)
    db.commit()
    db.expire_all()
    return out


# ---- fairness

def test_abandoned_checkouts_do_not_starve_a_newer_paid_one(db, wallet, monkeypatch):
    for i in range(6):
        _checkout(db, wallet, age=timedelta(hours=5, minutes=i))
    paid, _ = _checkout(db, wallet, state="paid")
    monkeypatch.setattr(reconcile.reconcile_pending, "__defaults__", (None, 3))
    outs = [_run(db) for _ in range(3)]
    assert [o["checked"] for o in outs] == [3, 3, 3]  # bounded
    assert db.get(Checkout, paid).status == "paid" and api.wallet_balance(db, wallet[1]) == 700


def test_failing_checkouts_go_to_the_back_too(db, wallet, monkeypatch):
    bad = {_checkout(db, wallet, age=timedelta(hours=5))[1] for _ in range(3)}
    paid, _ = _checkout(db, wallet, state="paid")
    fake = get_provider("fake")
    real = fake.retrieve_checkout

    def retrieve(ref):
        if ref in bad:
            raise httpx.ConnectError("down")
        return real(ref)

    monkeypatch.setattr(fake, "retrieve_checkout", retrieve)
    monkeypatch.setattr(reconcile.reconcile_pending, "__defaults__", (None, 3))
    assert _run(db)["error"] == 3
    _run(db)
    assert db.get(Checkout, paid).status == "paid"


def test_a_checkout_another_worker_took_is_not_asked_again(db, wallet):
    cid, _ = _checkout(db, wallet)
    now = utcnow()
    assert reconcile._claim(db, cid, None, now) is True
    assert reconcile._claim(db, cid, None, now) is False  # the second worker read the list before the first stamped it
    assert reconcile._claim(db, cid, now, now + timedelta(minutes=10)) is True


# ---- refunds and disputes through the ledger

@pytest.mark.parametrize("refunded,balance,status", [(700, 0, "refunded"), (200, 500, "paid")])
def test_refund_before_reconciliation_is_applied(db, wallet, client, refunded, balance, status):
    cid, ref = _checkout(db, wallet, state="paid", refunded_minor=refunded)
    assert _run(db)["stored:processed"] == 1
    c = db.get(Checkout, cid)
    assert (c.status, c.refunded_minor, api.wallet_balance(db, wallet[1])) == (status, refunded, balance)
    # both real webhooks turn up late: nothing moves again
    fake = get_provider("fake")
    fake.checkouts[ref]["amount_minor"] = 700
    body, headers = fake.make_webhook(ref, "paid")
    assert client.post("/v1/payments/webhooks/fake", content=body, headers=headers).json()["status"] == status
    fake.checkouts[ref]["amount_minor"] = refunded
    body, headers = fake.make_webhook(ref, "refunded")
    assert client.post("/v1/payments/webhooks/fake", content=body, headers=headers).json()["status"] == status
    db.expire_all()
    assert api.wallet_balance(db, wallet[1]) == balance


def test_refund_is_held_with_a_payment_that_does_not_match(db, wallet):
    _checkout(db, wallet, state="paid", paid_minor=1, refunded_minor=1)
    assert _run(db)["stored:held"] == 1
    rows = _inbox(db)
    assert {k: (r.status, r.result) for k, r in rows.items()} == {
        "paid": ("held", "amount_mismatch"), "refunded": ("held", "amount_mismatch")}
    assert api.wallet_balance(db, wallet[1]) == 0


def test_refund_that_cannot_be_applied_now_stays_queued_with_the_payment(db, wallet, monkeypatch):
    from agora.modules.payments import inbox

    _checkout(db, wallet, state="paid", refunded_minor=700)
    real = co._mark_paid
    monkeypatch.setattr(co, "_mark_paid", lambda *a: (_ for _ in ()).throw(RuntimeError("hiccup")))
    _run(db)
    monkeypatch.setattr(co, "_mark_paid", real)
    assert {r.status for r in _inbox(db).values()} == {"pending"} and api.wallet_balance(db, wallet[1]) == 0
    for _ in range(2):  # whichever half the worker reaches first
        inbox.process_pending(db)
        db.commit()
    db.expire_all()
    assert api.wallet_balance(db, wallet[1]) == 0
    assert {r.status for r in _inbox(db).values()} == {"processed"}


@pytest.mark.parametrize("hold", ["disputed", "refunded_at_provider", "refund_state_unknown"])
def test_disputed_or_unclear_payment_is_held_and_staff_retry_asks_again(db, wallet, client, make_user, hold):
    cid, ref = _checkout(db, wallet, state="paid", hold=hold)
    assert _run(db)["stored:held"] == 1 and _run(db)["stored:held"] == 1
    assert api.wallet_balance(db, wallet[1]) == 0 and db.get(Checkout, cid).status == "pending"
    staff = auth(make_user("Staff"), "admin")
    rid = _inbox(db)["paid"].id
    out = client.post(f"/v1/payments/admin/webhooks/{rid}/retry", headers=staff).json()
    assert (out["status"], out["result"]) == ("held", hold)  # nothing changed at the provider: still no credit
    db.expire_all()
    assert api.wallet_balance(db, wallet[1]) == 0
    get_provider("fake").checkouts[ref].update(hold="", refunded_minor=300)  # settled in our favour, part refunded
    out = client.post(f"/v1/payments/admin/webhooks/{rid}/retry", headers=staff).json()
    assert (out["status"], out["result"]) == ("processed", "paid")
    db.expire_all()
    assert api.wallet_balance(db, wallet[1]) == 400


def test_staff_retry_while_the_provider_is_down_changes_nothing(db, wallet, client, make_user, monkeypatch):
    _checkout(db, wallet, state="paid", hold="disputed")
    _run(db)
    fake = get_provider("fake")
    monkeypatch.setattr(fake, "retrieve_checkout", lambda ref: (_ for _ in ()).throw(httpx.ConnectError("down")))
    out = client.post(f"/v1/payments/admin/webhooks/{_inbox(db)['paid'].id}/retry",
                      headers=auth(make_user("Staff"), "admin"))
    assert out.status_code == 200 and out.json()["status"] == "held"
    assert out.json()["last_error"] == "provider_ConnectError" and api.wallet_balance(db, wallet[1]) == 0


def test_staff_retry_drops_a_refund_that_failed_at_the_provider(db, wallet, client, make_user):
    _checkout(db, wallet, state="paid", hold="disputed", refunded_minor=100)
    _run(db)
    rows = _inbox(db)
    assert rows["refunded"].status == "held"
    ref = db.execute(select(Checkout.provider_ref)).scalar_one()
    get_provider("fake").checkouts[ref].update(hold="", refunded_minor=0)
    client.post(f"/v1/payments/admin/webhooks/{rows['paid'].id}/retry", headers=auth(make_user("Staff"), "admin"))
    rows = _inbox(db)
    assert (rows["paid"].status, rows["refunded"].status) == ("processed", "ignored")
    assert api.wallet_balance(db, wallet[1]) == 700


def test_late_paid_webhook_does_not_credit_a_disputed_payment(db, wallet, client):
    _, ref = _checkout(db, wallet, state="paid", hold="disputed")
    _run(db)
    body, headers = get_provider("fake").make_webhook(ref)
    r = client.post("/v1/payments/webhooks/fake", content=body, headers=headers)
    assert r.json() == {"status": "held_for_review"}
    db.expire_all()
    assert api.wallet_balance(db, wallet[1]) == 0
    assert not db.execute(select(LedgerTransaction)).scalars().all()


# ---- what the adapters read (mocked HTTP)

def _stripe(charge, disputes=None, seen=None, intent=True, session=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append((request.url.path, dict(request.url.params)))
        if request.url.path == "/v1/disputes":
            return httpx.Response(200, json={"data": disputes or [], "has_more": False})
        pi = {"id": "pi_1", "latest_charge": charge} if intent else "pi_1"
        return httpx.Response(200, json={"id": "cs_1", "status": "complete", "payment_status": "paid",
                                         "amount_total": 1000, "currency": "usd", "client_reference_id": "chk1",
                                         "payment_intent": pi, **(session or {})})

    return StripeProvider("sk_test_x", "whsec_x", client=httpx.Client(transport=httpx.MockTransport(handler)))


def _charge(**over):
    return {"id": "ch_1", "status": "succeeded", "amount": 1000, "amount_refunded": 0, "refunded": False,
            "disputed": False, "currency": "usd", **over}


def test_stripe_reads_refunds_from_the_expanded_charge():
    seen = []
    ev = _stripe(_charge(amount_refunded=1000, refunded=True), seen=seen).retrieve_checkout("cs_1")
    assert (ev.kind, ev.amount_minor, ev.refunded_minor, ev.hold) == ("paid", 1000, 1000, "")
    assert seen == [("/v1/checkout/sessions/cs_1", {"expand[]": "payment_intent.latest_charge"})]
    ev = _stripe(_charge(amount_refunded=250)).retrieve_checkout("cs_1")
    assert (ev.refunded_minor, ev.hold) == (250, "")
    ev = _stripe(_charge()).retrieve_checkout("cs_1")
    assert (ev.refunded_minor, ev.hold) == (0, "")


@pytest.mark.parametrize("statuses,hold", [(["needs_response"], "disputed"), (["lost"], "disputed"),
                                           (["prevented"], "disputed"), ([], "disputed"), (["won", "lost"], "disputed"),
                                           (["won"], ""), (["warning_closed"], "")])
def test_stripe_dispute_is_held_unless_it_was_won(statuses, hold):
    seen = []
    p = _stripe(_charge(disputed=True), [{"status": s} for s in statuses], seen)
    assert p.retrieve_checkout("cs_1").hold == hold
    assert seen[1] == ("/v1/disputes", {"charge": "ch_1", "limit": "100"})


def test_stripe_unclear_answers_are_held_not_credited():
    for charge in (None, "ch_1", _charge(status="failed"), _charge(amount_refunded=None), _charge(refunded=True)):
        assert _stripe(charge).retrieve_checkout("cs_1").hold == "refund_state_unknown"
    assert _stripe(_charge(), intent=False).retrieve_checkout("cs_1").hold == "refund_state_unknown"
    ev = _stripe(_charge(amount_refunded=5, currency="eur")).retrieve_checkout("cs_1")
    assert (ev.hold, ev.refunded_minor) == ("refunded_at_provider", 0)
    free = {"payment_status": "no_payment_required", "payment_intent": None, "amount_total": 0}
    assert _stripe(None, session=free).retrieve_checkout("cs_1").hold == ""


@pytest.mark.parametrize("answer,hold", [
    ((200, []), ""), ((200, [{"id": "p", "name": "Refund otherInvoice", "description": None}]), ""),
    ((200, [{"id": "p", "name": "Refund inv1", "archived": True}]), "refunded_at_provider"),
    ((200, [{"id": "p", "name": "x", "description": "for inv1"}]), "refunded_at_provider"),
    ((403, {}), "refund_state_unknown"), ((404, {}), "refund_state_unknown")])
def test_btcpay_refunded_invoice_is_held(answer, hold):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/stores/store1/pull-payments":
            assert request.url.params["includeArchived"] == "true"
            return httpx.Response(answer[0], json=answer[1])
        return httpx.Response(200, json={"id": "inv1", "status": "Settled", "metadata": {"orderId": "chk9"}})

    p = BTCPayProvider("https://btcpay.invalid", "k", "store1", "s",
                       client=httpx.Client(transport=httpx.MockTransport(handler)))
    ev = p.retrieve_checkout("inv1")
    assert (ev.kind, ev.hold) == ("paid", hold)
