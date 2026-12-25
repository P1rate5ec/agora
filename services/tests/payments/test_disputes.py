"""Refunds and chargebacks, also after the money was spent: the wallet mirrors the custodian, each event applies once in
any order, never more is taken back than came in, and a share paid with that money is open again."""
import json
import time

import pytest

from agora.core.models import EventLog
from agora.modules.payments import api, ledger, splits
from agora.modules.payments.models import Checkout, ContributionRequest, WebhookInbox
from agora.modules.payments.providers.stripe import StripeProvider, compute_signature
from tests.payments.helpers import THIS, assert_sound, balance, event, group_of, paid_topup, wallet


@pytest.fixture
def topup(client, db, make_user):
    u = make_user("Payer")
    w = wallet(db, "user", u.id)
    return u, w, paid_topup(client, db, w, u)


def _row(db, c):
    db.expire_all()
    return db.get(Checkout, c["checkout_id"])


def _notes(db, kind):
    return [e.payload for e in db.query(EventLog).filter(EventLog.type == "notify") if e.payload["kind"] == kind]


def test_chargeback_after_the_money_was_spent(client, db, topup):
    u, w, c = topup
    assert api.charge_wallet(db, w, 900, "server", "bill")
    db.commit()
    assert event(client, c, "dispute_open", "d1", 1000, detail="dp_1:needs_response").json()["status"] == "dispute_open"
    assert balance(db, w) == 100  # opening a dispute moves no money by itself
    assert event(client, c, "dispute_debit", "d2", 1000, detail="dp_1:needs_response").status_code == 200
    assert balance(db, w) == -900 and _row(db, c).disputed_minor == 1000
    assert api.charge_wallet(db, w, 1, "more", "bill2") is False  # below zero: nothing can be paid
    db.commit()  # the refused charge still holds the wallet's row lock (Postgres): end it before the next event
    assert len(_notes(db, "payments.topup_disputed")) == 1
    low = _notes(db, "payments.wallet_low")
    assert len(low) == 1 and low[0]["user_id"] == u.id  # told although no warning level is set
    # delivered again, also under a new event id: nothing more
    event(client, c, "dispute_debit", "d2", 1000, detail="dp_1:needs_response")
    event(client, c, "dispute_debit", "d2b", 1000, detail="dp_1:under_review")
    assert balance(db, w) == -900
    # won: the money comes back once
    event(client, c, "dispute_credit", "d3", 1000, detail="dp_1:won")
    event(client, c, "dispute_credit", "d3b", 1000, detail="dp_1:won")
    event(client, c, "dispute_closed", "d4", 1000, detail="dp_1:won")
    row = _row(db, c)
    assert balance(db, w) == 100 and row.disputed_minor == 0 and row.dispute_state == "won"
    assert_sound(db)


def test_lost_dispute_keeps_the_debit(client, db, topup):
    _u, w, c = topup
    event(client, c, "dispute_debit", "a", 1000, detail="dp_1:needs_response")
    event(client, c, "dispute_closed", "b", 1000, detail="dp_1:lost")
    assert balance(db, w) == 0 and _row(db, c).dispute_state == "lost"
    assert event(client, c, "paid", "again").status_code == 200  # a late duplicate "paid" credits nothing
    assert balance(db, w) == 0
    assert_sound(db)


def test_events_in_the_wrong_order_wait_and_then_apply_once(client, db, make_user):
    from agora.modules.payments import checkout as co
    from agora.modules.payments import inbox

    u = make_user()
    w = wallet(db, "user", u.id)
    c = co.create_checkout(db, w, u.id, 1000, "card")
    db.commit()
    assert event(client, c, "dispute_credit", "e3", 1000, detail="dp_9:won").status_code == 503
    assert event(client, c, "dispute_debit", "e2", 1000, detail="dp_9:needs_response").status_code == 503
    assert balance(db, w) == 0
    event(client, c, "paid", "e1")
    for _ in range(2):
        inbox.process_pending(db)
        db.commit()
    assert balance(db, w) == 1000 and _row(db, c).disputed_minor == 0
    assert {r.status for r in db.query(WebhookInbox)} == {"processed"}
    assert_sound(db)


def test_refund_and_chargeback_together_never_exceed_the_topup(client, db, topup):
    _u, w, c = topup
    event(client, c, "refunded", "r1", 400)
    assert event(client, c, "dispute_debit", "d1", 700, detail="dp_1:x").json()["status"] == "held_for_review"
    assert balance(db, w) == 600
    event(client, c, "dispute_debit", "d2", 600, detail="dp_2:x")
    assert balance(db, w) == 0
    assert event(client, c, "refunded", "r2", 401).json()["status"] == "held_for_review"
    assert event(client, c, "refunded", "r0", 0).status_code == 200  # "0 refunded" is not "all refunded"
    assert balance(db, w) == 0
    assert_sound(db)


def test_wrong_currency_is_held(client, db, topup):
    _u, w, c = topup
    for kind in ("refunded", "dispute_debit"):
        r = event(client, {**c, "currency": "EUR"}, kind, f"x-{kind}", 500, detail="dp_1:x")
        assert r.json()["status"] == "held_for_review"
    assert balance(db, w) == 1000


def test_share_reopens_when_its_payment_goes_back(client, db, make_user):
    g, (a, b, _c) = group_of(db, make_user)
    plan = splits.create_plan(db, g.id, a.id, "single", 1000, payer_user_id=b.id)
    splits.open_period(db, plan, THIS)
    share = splits.contributions(db, g.id)[0]
    db.commit()
    from agora.modules.payments import checkout as co

    c = co.create_checkout(db, share.wallet_id, b.id, 1000, "card", contribution_id=share.id)
    db.commit()
    event(client, c, "paid", "p")

    def state():
        db.expire_all()
        s = db.get(ContributionRequest, share.id)
        return s.status, s.paid_by

    assert state() == ("paid", b.id)
    event(client, c, "refunded", "r1", 300)
    assert state() == ("paid", b.id)  # part of it is still there
    event(client, c, "dispute_debit", "d1", 700, detail="dp_1:x")
    assert state() == ("open", None)
    # paid another way: the same card payment coming back or going again no longer touches the share
    api.credit_wallet(db, wallet(db, "user", a.id), 5000, "seed", "seed")
    assert splits.pay_from_wallet(db, share.id, a.id)
    db.commit()
    event(client, c, "dispute_credit", "d2", 700, detail="dp_1:won")
    assert state() == ("paid", a.id)
    assert_sound(db)


def test_stripe_dispute_and_refund_events_find_the_checkout_by_payment_intent(client, db, make_user, monkeypatch):
    """Dispute objects do not carry the checkout's metadata: the PaymentIntent learned from the paid event links them."""
    from agora.modules.payments import providers

    prov = StripeProvider("sk_test_x", "whsec_test")
    providers.set_provider("stripe", prov)
    try:
        u = make_user()
        w = wallet(db, "user", u.id)
        c = Checkout(wallet_id=w, payer_user_id=u.id, amount_minor=1000, method="card", provider="stripe", provider_ref="cs_1")
        db.add(c)
        db.commit()

        def send(etype, eid, obj):
            raw = json.dumps({"id": eid, "type": etype, "data": {"object": obj}}).encode()
            t = int(time.time())
            return client.post("/v1/payments/webhooks/stripe", content=raw,
                               headers={"stripe-signature": f"t={t},v1={compute_signature('whsec_test', t, raw)}"})

        dispute = {"id": "dp_1", "object": "dispute", "amount": 1000, "currency": "usd", "payment_intent": "pi_1",
                   "charge": "ch_1", "metadata": {}, "status": "needs_response"}
        assert send("charge.dispute.funds_withdrawn", "ev0", dispute).status_code == 503  # its payment is not known yet
        assert send("checkout.session.completed", "ev1", {"id": "cs_1", "client_reference_id": c.id, "payment_status": "paid",
                    "amount_total": 1000, "currency": "usd", "payment_intent": "pi_1"}).json() == {"status": "paid"}
        assert send("charge.dispute.created", "ev2", dispute).json() == {"status": "dispute_open"}
        assert send("charge.dispute.funds_withdrawn", "ev0", dispute).json() == {"status": "dispute_debited"}
        assert balance(db, w) == 0
        assert send("charge.dispute.funds_reinstated", "ev3", {**dispute, "status": "won"}).json() == {"status": "dispute_returned"}
        assert send("charge.dispute.closed", "ev4", {**dispute, "status": "won"}).json() == {"status": "dispute_won"}
        assert send("charge.refunded", "ev5", {"id": "ch_1", "amount_refunded": 250, "currency": "usd",
                                               "payment_intent": {"id": "pi_1"}}).json() == {"status": "paid"}
        assert balance(db, w) == 750
        assert_sound(db)
    finally:
        providers.set_provider("stripe", None)


def test_partial_bitcoin_payment_is_kept_for_staff_not_lost(client, db, make_user):
    from agora.modules.payments import checkout as co

    u = make_user()
    w = wallet(db, "user", u.id)
    c = co.create_checkout(db, w, u.id, 1000, "crypto")
    db.commit()
    assert event(client, c, "expired", "x1", detail="partially_paid").json()["status"] == "held_for_review"
    assert _row(db, c).status == "expired" and balance(db, w) == 0
    c2 = paid_topup(client, db, w, u)
    assert event(client, c2, "expired", "x2", detail="invalid").json()["status"] == "held_for_review"
    assert balance(db, w) == 1000


def test_btcpay_parses_partial_and_invalid():
    from agora.modules.payments.providers.btcpay import BTCPayProvider, sign

    p = BTCPayProvider("https://btcpay.invalid", "k", "store", "secret")

    def parse(**data):
        raw = json.dumps({"storeId": "store", "invoiceId": "inv", "deliveryId": "d", **data}).encode()
        return p.parse_webhook(raw, {"BTCPay-Sig": sign("secret", raw)})

    assert parse(type="InvoiceExpired", partiallyPaid=True).detail == "partially_paid"
    assert parse(type="InvoiceExpired", partiallyPaid=False).detail == ""
    assert parse(type="InvoiceInvalid").detail == "invalid"


def test_ledger_kinds_do_not_collide(db, make_user):
    """A refund and a chargeback with one key are two operations (keys are scoped by kind)."""
    w = wallet(db, "user", make_user().id)
    ledger.credit(db, w, 1000, "top", "t")
    assert ledger.refund_debit(db, w, 100, "m", "same", "fake")
    assert ledger.refund_debit(db, w, 100, "m", "same", "fake", kind="chargeback")
    assert not ledger.refund_debit(db, w, 100, "m", "same", "fake", kind="chargeback")
    assert ledger.balance(db, w) == 800
