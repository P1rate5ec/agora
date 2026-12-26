"""Agora's fee on card deals: billed exactly once per accepted step, or split off by the partner and returned exactly."""
import json
import time

import pytest

from agora.core.errors import Conflict
from agora.modules.escrow import api, compliance, fees, payout, providers, service, settlement
from agora.modules.escrow.stripe_connect import StripeConnectEscrow, compute_signature
from tests.conftest import auth

from .flow import B, calls, cfg, delivered, funded, hold, hook, pay, signed, states, steps


@pytest.fixture(autouse=True)
def _production():
    cfg()


def _split_mode():
    cfg(card_fee_mode="application")


def _accept(db, did, buyer):
    for m in steps(db, did):
        settlement.approve_release(db, did, m.id, buyer.id)
    pay(db)


def _lines(db, did):
    return [(f["amount_minor"], f["status"]) for f in fees.of_deal(db, service.get_deal(db, did))]


def test_each_accepted_step_is_billed_once(db, make_user, client):
    buyer, seller = make_user(), make_user()
    did = delivered(db, buyer, seller, (1000, 333))
    _accept(db, did, buyer)
    assert _lines(db, did) == [(30, "due"), (10, "due")]
    assert [c["amount_minor"] for c in calls("release")] == [1000, 333]  # invoiced: the seller is paid in full
    api.tick(db)
    assert len(_lines(db, did)) == 2
    db.commit()
    out = client.get(f"{B}/fees", headers=auth(seller)).json()
    assert out["totals"] == [{"currency": "USD", "status": "due", "amount_minor": 40, "count": 2}]
    assert client.get(f"{B}/fees", headers=auth(buyer)).json()["lines"] == []
    assert client.get(f"{B}/deals/{did}", headers=auth(buyer)).json()["fees"] == []
    assert len(client.get(f"{B}/deals/{did}", headers=auth(seller)).json()["fees"]) == 2


def test_a_returned_payout_is_not_billed_twice(db, make_user):
    buyer, seller = make_user(), make_user()
    did = delivered(db, buyer, seller)
    _accept(db, did, buyer)
    row = payout.rows_of(db, steps(db, did)[0].id)[0]
    payout.apply_update(db, row.id, "failed", event_id="back")
    assert _lines(db, did) == [(30, "void")]
    payout.retry(db, did, steps(db, did)[0].id, seller.id)
    pay(db)
    assert _lines(db, did) == [(30, "due")]


def test_a_line_missing_from_before_the_table_is_written(db, make_user):
    from agora.modules.escrow.models import EscrowFee

    buyer, seller = make_user(), make_user()
    did = delivered(db, buyer, seller)
    _accept(db, did, buyer)
    db.query(EscrowFee).delete()
    api.tick(db)
    api.tick(db)
    assert _lines(db, did) == [(30, "due")]


def test_group_and_refunded_steps_owe_nothing(db, make_user):
    buyer, seller = make_user(), make_user()
    did = funded(db, buyer, seller)
    api.refund_milestone(db, did, steps(db, did)[0].id)
    pay(db)
    assert _lines(db, did) == []


def test_admins_track_the_bill(db, make_user, client):
    buyer, seller, boss = make_user(), make_user(), make_user()
    did = delivered(db, buyer, seller)
    _accept(db, did, buyer)
    db.commit()
    url, admin = f"{B}/staff/fees", auth(boss, "admin")
    assert client.get(url, headers=auth(seller)).status_code == 403
    assert client.get(url, headers=auth(boss, "moderator")).status_code == 403
    line = client.get(url + "?status=due", headers=admin).json()["lines"][0]
    assert client.post(f"{url}/{line['id']}", json={"status": "invoiced"}, headers=admin).status_code == 400
    r = client.post(f"{url}/{line['id']}", json={"status": "invoiced", "invoice_ref": "A-1"}, headers=admin)
    assert r.json()["status"] == "invoiced" and r.json()["invoice_ref"] == "A-1"
    assert client.post(f"{url}/{line['id']}", json={"status": "paid"}, headers=admin).json()["status"] == "paid"
    assert client.post(f"{url}/{line['id']}", json={"status": "waived"}, headers=admin).status_code == 409


def test_an_admin_cannot_waive_their_own_fee(db, make_user):
    buyer, seller = make_user(), make_user()
    did = delivered(db, buyer, seller)
    _accept(db, did, buyer)
    with pytest.raises(Conflict):
        fees.move(db, fees.of_deal(db, service.get_deal(db, did))[0]["id"], "waived", seller.id)


# --- split off by the partner ---------------------------------------------------------------------------
def _balance(total):
    """What the fake partner's calls leave in the seller's account, and with Agora."""
    split = calls("create_hold")[-1]["fee_minor"]
    back = sum(c["amount_minor"] for c in calls("fee_refund"))
    out = sum(c["amount_minor"] for c in calls("release")) + sum(c["amount_minor"] for c in calls("refund"))
    return total - split + back - out, split - back


@pytest.mark.parametrize("amounts", [(1000,), (333, 335, 17), (1, 2, 10_001)])
def test_split_mode_pays_net_and_balances(db, make_user, amounts):
    _split_mode()
    buyer, seller = make_user(), make_user()
    did = delivered(db, buyer, seller, amounts)
    _accept(db, did, buyer)
    want = sum((a * 300 + 5000) // 10_000 for a in amounts)
    assert _balance(sum(amounts)) == (0, want)
    assert sum(a for a, _ in _lines(db, did)) == want and all(s == "collected" for _, s in _lines(db, did))


def test_split_mode_returns_the_fee_before_the_refund(db, make_user):
    _split_mode()
    buyer, seller = make_user(), make_user()
    did = funded(db, buyer, seller, (333, 667))
    for m in steps(db, did):
        api.refund_milestone(db, did, m.id)
    pay(db)
    order = [op for op, _ in providers.get_card_provider().calls if op in ("fee_refund", "refund")]
    assert order == ["fee_refund", "refund"] * 2
    assert _balance(1000) == (0, 0) and states(db, did) == ["refunded", "refunded"]


@pytest.mark.parametrize("bps", [1, 3333, 5000, 9999])
def test_split_mode_dispute_split_balances(db, make_user, monkeypatch, bps):
    monkeypatch.setattr(settlement, "_governance", lambda: (_ for _ in ()).throw(ImportError()))
    _split_mode()
    buyer, seller, mod = make_user(), make_user(), make_user()
    did = funded(db, buyer, seller, (333, 1001))
    case = settlement.open_dispute(db, did, buyer.id, "x")["dispute_id"]
    settlement.resolve_local(db, case, mod.id, True, bps, 10_000 - bps)
    pay(db)
    seller_left, agora = _balance(1334)
    assert seller_left == 0 and agora == sum(a for a, _ in _lines(db, did))


def test_the_mode_is_fixed_when_the_payment_opens(db, make_user):
    buyer, seller = make_user(), make_user()
    did = signed(db, buyer, seller)
    service.fund(db, did, buyer.id)
    _split_mode()  # the operator switches while a payment is open
    hook(db, "funded", hold(db, did), event_id="x")
    service.deliver(db, did, steps(db, did)[0].id, seller.id, note="done")
    _accept(db, did, buyer)
    assert calls("release")[0]["amount_minor"] == 1000 and _lines(db, did) == [(30, "due")]


def test_a_late_payment_goes_back_with_its_fee(db, make_user):
    _split_mode()
    buyer, seller = make_user(), make_user()
    did = signed(db, buyer, seller)
    service.fund(db, did, buyer.id)
    page = hold(db, did)
    service.cancel(db, did, buyer.id)
    hook(db, "funded", page, event_id="late")
    pay(db)
    assert _balance(1000) == (0, 0) and calls("refund")[0]["amount_minor"] == 1000


def test_a_lost_chargeback_returns_the_fee(db, make_user):
    _split_mode()
    buyer, seller = make_user(), make_user()
    did = funded(db, buyer, seller)
    hook(db, "chargeback_closed", hold(db, did), object_id="dp", event_id="e", status="lost", amount_minor=1000)
    pay(db)
    assert sum(c["amount_minor"] for c in calls("fee_refund")) == 30 and states(db, did) == ["refunded"]


# --- a payment nobody told us about -----------------------------------------------------------------------
def _paid_silently(db, buyer, seller):
    did = signed(db, buyer, seller)
    service.fund(db, did, buyer.id)
    providers.get_card_provider().set_status(hold(db, did), "paid")
    return did


def test_a_payment_whose_message_was_lost_is_found(db, make_user):
    buyer, seller = make_user(), make_user()
    did = _paid_silently(db, buyer, seller)
    api.tick(db)
    pay(db)
    assert service.get_deal(db, did).state == "funded"


def test_coming_back_after_paying_does_not_open_a_second_page(db, make_user):
    buyer, seller = make_user(), make_user()
    did = _paid_silently(db, buyer, seller)
    assert service.fund(db, did, buyer.id)["state"] == "funded" and len(calls("create_hold")) == 1


def test_an_expired_page_is_replaced(db, make_user):
    buyer, seller = make_user(), make_user()
    did = signed(db, buyer, seller)
    service.fund(db, did, buyer.id)
    old = hold(db, did)
    providers.get_card_provider().set_status(old, "expired")
    assert service.fund(db, did, buyer.id)["checkout_url"] and hold(db, did) != old


def test_cancelling_a_payment_that_was_just_made_sends_it_back(db, make_user):
    buyer, seller = make_user(), make_user()
    did = _paid_silently(db, buyer, seller)
    prov = providers.get_card_provider()

    def refused(*a, **k):
        raise ValueError("already paid")

    prov.cancel_hold = refused
    service.cancel(db, did, buyer.id)
    pay(db)
    pay(db)
    assert [c["amount_minor"] for c in calls("refund")] == [1000]


# --- the Stripe adapter's requests (recorded, never sent) ---------------------------------------------------
class _Stripe:
    def __init__(self):
        self.sent = []
        self.adapter = StripeConnectEscrow(self, webhook_secret="s", api_base="https://api.invalid")

    def __call__(self, method, url, form, headers):
        path = url.split("/v1", 1)[1]
        self.sent.append((method, path, form, headers))
        if path == "/checkout/sessions":
            return {"id": "cs_1", "url": "https://pay.invalid/cs_1", "status": "open"}
        if path == "/checkout/sessions/cs_1":
            return {"id": "cs_1", "object": "checkout.session", "payment_status": "paid", "status": "complete",
                    "payment_intent": "pi_1", "amount_total": 1000, "currency": "eur", "metadata": {"deal_id": "d"}}
        if path == "/payment_intents/pi_1":
            return {"id": "pi_1", "latest_charge": {"application_fee": "fee_1"}}
        return {"id": "x_1", "status": "succeeded", "data": []}

    def event(self, kind, obj):
        body = json.dumps({"id": "evt", "type": kind, "account": "acct_1", "data": {"object": obj}}).encode()
        now = int(time.time())
        return self.adapter.parse_webhook(body, f"t={now},v1={compute_signature('s', now, body)}")


def test_stripe_hosted_page_and_fee_requests():
    s = _Stripe()
    h = s.adapter.create_hold("d", 1000, "EUR", "k", "acct_1", fee_minor=30, return_url="https://a.invalid/escrow/d")
    method, path, form, headers = s.sent[0]
    assert (method, path, h["ref"], h["checkout_url"]) == ("POST", "/checkout/sessions", "cs_1", "https://pay.invalid/cs_1")
    assert form["payment_intent_data[application_fee_amount]"] == 30 and headers["Stripe-Account"] == "acct_1"
    assert "transfer_data[destination]" not in form and "payment_intent_data[transfer_data][destination]" not in form
    s.adapter.refund("cs_1", 400, "r", seller_account="acct_1")
    assert s.sent[-1][2]["payment_intent"] == "pi_1"
    s.adapter.refund_fee("cs_1", 12, "f", seller_account="acct_1")
    method, path, form, headers = s.sent[-1]
    assert path == "/application_fees/fee_1/refunds" and form["amount"] == 12
    assert "Stripe-Account" not in headers and headers["Idempotency-Key"] == "f"


def test_stripe_page_events_name_the_payment():
    s = _Stripe()
    page = {"id": "cs_1", "object": "checkout.session", "payment_status": "paid", "payment_intent": "pi_1",
            "amount_total": 1000, "currency": "eur", "metadata": {"deal_id": "d"}}
    evt = s.event("checkout.session.completed", page)
    assert (evt["type"], evt["hold_ref"], evt["payment_ref"], evt["amount_minor"]) == ("funded", "cs_1", "pi_1", 1000)
    assert s.event("checkout.session.completed", {**page, "payment_status": "unpaid"})["type"] == "page_unpaid"
    own = {"id": "pi_1", "object": "payment_intent", "metadata": {"deal_id": "d", "agora_page": "1"}}
    assert s.event("payment_intent.succeeded", own)["type"] == "page_payment"
    asked = s.adapter.hold_event("cs_1", "acct_1")
    assert (asked["amount_minor"], asked["payment_ref"], asked["account"]) == (1000, "pi_1", "acct_1")


def test_a_deal_paid_on_a_page_is_known_by_its_payment(db, make_user):
    """The same page message twice, then a chargeback that names only the payment."""
    from agora.modules.escrow import webhooks

    buyer, seller = make_user(), make_user()
    did = signed(db, buyer, seller)
    service.fund(db, did, buyer.id)
    page = hold(db, did)
    evt = {"type": "funded", "hold_ref": page, "payment_ref": "pi_9", "deal_id": did, "amount_minor": 1000,
           "currency": "USD", "account": None, "event_id": "e1"}
    prov = providers.get_card_provider()
    prov.parse_webhook = lambda body, sig: dict(evt)
    for _ in range(2):
        webhooks.card_webhook(db, b"", "")
    assert service.get_deal(db, did).state == "funded" and hold(db, did) == "pi_9"
    evt.update(type="chargeback_opened", hold_ref="pi_9", payment_ref=None, deal_id=None, object_id="dp", event_id="e2")
    webhooks.card_webhook(db, b"", "")
    assert (service.get_deal(db, did).meta["chargeback"] or {})["status"] == "open"


def test_a_page_of_a_cancelled_deal_that_is_paid_twice_over_goes_back_once(db, make_user):
    from agora.modules.escrow import webhooks

    buyer, seller = make_user(), make_user()
    did = signed(db, buyer, seller)
    service.fund(db, did, buyer.id)
    page = hold(db, did)
    service.cancel(db, did, buyer.id)
    evt = {"type": "funded", "hold_ref": page, "payment_ref": "pi_9", "deal_id": did, "amount_minor": 1000,
           "currency": "USD", "account": None, "event_id": "e1"}
    providers.get_card_provider().parse_webhook = lambda body, sig: dict(evt)
    for _ in range(3):
        webhooks.card_webhook(db, b"", "")
        pay(db)
    assert [c["amount_minor"] for c in calls("refund")] == [1000]


def test_unknown_fee_mode_is_the_invoice(monkeypatch):
    monkeypatch.setenv("AGORA_ESCROW_CARD_FEE_MODE", "Applicaton")
    assert compliance.card_fee_mode() == "invoice"
    monkeypatch.setenv("AGORA_ESCROW_CARD_FEE_MODE", "application")
    assert compliance.card_fee_mode() == "application"


def test_the_fake_partner_refuses_too_much_fee_back():
    prov = providers.FakeCardEscrow()
    h = prov.create_hold("d", 100, "USD", "k", fee_minor=3)["ref"]
    with pytest.raises(ValueError):
        prov.refund_fee(h, 4, "f")
