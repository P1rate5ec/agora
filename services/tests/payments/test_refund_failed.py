"""A refund the partner accepted and could not deliver: the money is counted again, the payer knows, staff decide."""
import json

import pytest

from agora.core import sideeffects
from agora.core.ids import utcnow
from agora.modules.notifications.models import NotificationItem
from agora.modules.payments import ledger, orders
from agora.modules.payments.models import Checkout, WebhookInbox
from agora.modules.payments.providers import get_provider
from tests.conftest import auth
from tests.payments.helpers import API, assert_sound, balance, event, paid_topup, wallet

PURPOSE = "test:thing"


@pytest.fixture(autouse=True)
def _fresh_partner():
    get_provider("fake").refunds.clear()


@pytest.fixture
def admin(make_user):
    return make_user("Staff", is_admin=True)


def _run(db):
    for _ in range(3):
        sideeffects.drain(db)
        db.commit()
    db.expire_all()


def _refunded_order(client, db, payer) -> Checkout:
    """A one-off payment that nobody used and that went back to its card."""
    out = orders.pay_once(db, PURPOSE, payer.id, 500, "USD", "One survey")
    db.commit()
    c = db.get(Checkout, out["checkout_id"])
    assert event(client, c, "paid", "p1").status_code == 200
    orders.refund_order(db, PURPOSE)
    db.commit()
    _run(db)
    assert db.get(Checkout, c.id).status == "refunded" and len(get_provider("fake").refunds) == 1
    return db.get(Checkout, c.id)


def _failed(client, c, eid="rf1", refund="re_1", amount=500):
    return client_ok(event(client, c, "refund_failed", eid, amount, detail=f"{refund}:failed"))


def client_ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def _resolve(client, admin, row, action, note="talked to the bank"):
    return client.post(f"{API}/admin/webhooks/{row.id}/resolve", json={"action": action, "note": note}, headers=auth(admin, "admin"))


def _held(db) -> WebhookInbox:
    db.expire_all()
    return db.query(WebhookInbox).filter_by(kind="refund_failed").one()


def _kinds(db, user):
    return [n.kind for n in db.query(NotificationItem).filter_by(user_id=user.id)]


def test_a_failed_refund_is_held_told_and_not_repeated_by_itself(client, db, make_user, admin):
    payer = make_user("P")
    c = _refunded_order(client, db, payer)
    _failed(client, c)
    _failed(client, c)  # the same message twice
    _failed(client, c, "rf2")  # and once more under another event name
    db.expire_all()
    c = db.get(Checkout, c.id)
    assert (c.status, c.refunded_minor, balance(db, c.wallet_id)) == ("paid", 0, 500)
    assert _kinds(db, payer).count("payments.refund_failed") == 1 and _kinds(db, admin).count("payments.staff_refund_failed") == 1
    from datetime import timedelta

    orders.settle_orders(db, utcnow() + timedelta(days=3))
    orders.refund_order(db, PURPOSE)
    db.commit()
    _run(db)
    assert len(get_provider("fake").refunds) == 1 and orders.available(db, PURPOSE, "USD")["available_minor"] == 0
    assert_sound(db)


def test_staff_send_it_again_as_a_new_refund(client, db, make_user, admin):
    c = _refunded_order(client, db, make_user("P"))
    _failed(client, c)
    assert _resolve(client, admin, _held(db), "retry").status_code == 200
    _run(db)
    sent = get_provider("fake").refunds
    assert len(sent) == 2 and sent[0]["idempotency_key"] != sent[1]["idempotency_key"]
    assert db.get(Checkout, c.id).status == "refunded" and balance(db, c.wallet_id) == 0
    assert _resolve(client, admin, _held(db), "retry").status_code == 409  # decided once
    # the second one fails as well: held again, and staff return the money by hand
    _failed(client, c, "rf9", "re_2")
    row = db.query(WebhookInbox).filter_by(event_id="rf9").one()
    assert row.status == "held" and balance(db, c.wallet_id) == 500
    assert _resolve(client, admin, row, "paid_by_hand").status_code == 200
    _run(db)
    assert balance(db, c.wallet_id) == 0 and db.get(Checkout, c.id).status == "refunded" and len(sent) == 2
    assert_sound(db)


def test_money_of_a_one_off_payment_cannot_be_kept(client, db, make_user, admin):
    c = _refunded_order(client, db, make_user("P"))
    _failed(client, c)
    row = _held(db)
    assert _resolve(client, admin, row, "dismiss").status_code == 400
    assert _resolve(client, admin, row, "credit_reported").status_code == 400
    assert client.post(f"{API}/admin/webhooks/{row.id}/retry", headers=auth(admin, "admin")).status_code == 409
    assert client.post(f"{API}/admin/webhooks/{row.id}/resolve", json={"action": "retry", "note": "please"},
                       headers=auth(make_user("X"))).status_code == 403
    assert _held(db).status == "held"


def test_a_failed_refund_of_a_top_up_goes_back_into_the_wallet(client, db, make_user, admin):
    payer = make_user("P")
    wid = wallet(db, "user", payer.id)
    c = paid_topup(client, db, wid, payer, 1000)
    client_ok(event(client, c, "refunded", "r1", 400))
    assert balance(db, wid) == 600
    row_c = db.get(Checkout, c["checkout_id"])
    _failed(client, row_c, amount=400)
    assert balance(db, wid) == 1000 and "payments.refund_failed" in _kinds(db, payer)
    assert _resolve(client, admin, _held(db), "retry").status_code == 400
    assert _resolve(client, admin, _held(db), "dismiss").status_code == 200
    # a later refund of the same size is a new one, not a repeat of the old
    client_ok(event(client, c, "refunded", "r2", 400))
    assert balance(db, wid) == 600
    assert_sound(db)


def test_the_failure_can_arrive_before_the_refund(client, db, make_user, admin):
    payer = make_user("P")
    wid = wallet(db, "user", payer.id)
    c = paid_topup(client, db, wid, payer, 1000)
    r = event(client, c, "refund_failed", "rf1", 1000, detail="re_1:failed")
    assert r.status_code == 503 and balance(db, wid) == 1000  # kept, applied later
    client_ok(event(client, c, "refunded", "r1", 1000))
    assert balance(db, wid) == 0
    client_ok(event(client, c, "refund_failed", "rf1", 1000, detail="re_1:failed"))
    assert balance(db, wid) == 1000 and _held(db).status == "held"
    assert_sound(db)


@pytest.mark.parametrize("amount,currency", [(5000, None), (0, None), (400, "EUR")])
def test_numbers_that_do_not_fit_post_nothing(client, db, make_user, admin, amount, currency):
    payer = make_user("P")
    wid = wallet(db, "user", payer.id)
    c = paid_topup(client, db, wid, payer, 1000)
    client_ok(event(client, c, "refunded", "r1", 400))
    extra = {"currency": currency} if currency else {}
    client_ok(event(client, c, "refund_failed", "rf1", amount, detail="re_1:failed", **extra))
    assert balance(db, wid) == 600 and _held(db).status == "held"
    assert_sound(db)


@pytest.mark.parametrize("etype,status,kind", [
    ("refund.failed", "failed", "refund_failed"), ("refund.updated", "failed", "refund_failed"),
    ("charge.refund.updated", "canceled", "refund_failed"), ("refund.updated", "succeeded", "ignored"),
    ("refund.updated", "pending", "ignored")])
def test_stripe_reports_one_failure_under_several_names(etype, status, kind):
    import hashlib
    import hmac
    import time

    from agora.modules.payments.providers.stripe import StripeProvider

    p = StripeProvider("sk_test_x", "whsec_x")
    body = json.dumps({"id": "evt_1", "type": etype, "data": {"object": {
        "id": "re_7", "object": "refund", "status": status, "amount": 500, "currency": "usd", "payment_intent": "pi_1"}}}).encode()
    t = str(int(time.time()))
    sig = hmac.new(b"whsec_x", f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    e = p.parse_webhook(body, {"stripe-signature": f"t={t},v1={sig}"})
    assert e.kind == kind
    if kind == "refund_failed":
        assert (e.event_id, e.payment_ref, e.amount_minor, e.currency) == ("refund_failed:re_7", "pi_1", 500, "USD")


def test_ledger_names_the_return(client, db, make_user, admin):
    c = _refunded_order(client, db, make_user("P"))
    _failed(client, c)
    db.expire_all()
    assert "refund did not arrive" in [e.memo for e in db.query(ledger.LedgerTransaction)]
