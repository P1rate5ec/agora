"""Paying for one survey directly by card: exact price, published once, sent back whenever it was not used."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core import sideeffects
from agora.core.ids import utcnow
from agora.modules.payments import integrity, ledger, orders
from agora.modules.payments.models import Checkout, LedgerTransaction, Wallet
from agora.modules.payments.providers import get_provider
from agora.modules.surveys.models import Survey
from tests.conftest import auth
from tests.payments.helpers import event
from tests.surveys.test_surveys import _draft, _fund, _old

PHONE = {"User-Agent": "ZulipFlutter/1.0.0+1 (Android 14)"}


@pytest.fixture(autouse=True)
def _fresh_partner():
    get_provider("fake").refunds.clear()


def _publish(client, owner, sid, pay="card", **headers):
    return client.post(f"/v1/surveys/{sid}/publish", json={"pay": pay}, headers={**auth(owner), **headers})


def _survey(client, owner, sid):
    return client.get(f"/v1/surveys/{sid}", headers=auth(owner)).json()


def _page(client, db, owner, sid) -> Checkout:
    r = _publish(client, owner, sid)
    assert r.status_code == 402, r.text
    db.expire_all()
    return db.get(Checkout, r.json()["checkout"]["checkout_id"])


def _pay(client, db, c, eid="p1"):
    assert event(client, c, "paid", eid).status_code == 200
    _run(db)


def _run(db):
    """The after-commit hook has run what it could; run anything it queued in turn."""
    for _ in range(4):
        sideeffects.drain(db)
        db.commit()
    db.expire_all()


def _refunds():
    return [r["amount_minor"] for r in get_provider("fake").refunds]


def _transit(db, sid) -> int:
    db.expire_all()
    return sum(ledger.balance(db, w.id) for w in db.scalars(select(Wallet).where(Wallet.owner_id == f"order:surveys:{sid}")))


def _sound(db):
    db.expire_all()
    assert integrity.check(db)["ok"]


def _kinds(client, user):
    r = client.get("/v1/notifications", headers=auth(user)).json()
    return [n["kind"] for n in (r if isinstance(r, list) else r.get("items") or r.get("notifications") or [])]


def test_the_exact_price_publishes_once(client, db, make_user):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    c = _page(client, db, owner, sid)
    assert (c.amount_minor, c.currency) == (500, "CAD")
    assert _survey(client, owner, sid)["payment"]["checkout_id"] == c.id
    assert _page(client, db, owner, sid).id == c.id  # pressed twice: the same page
    _pay(client, db, c)
    _pay(client, db, c)  # delivered twice
    _pay(client, db, c, "p2")
    s = _survey(client, owner, sid)
    assert (s["status"], s["paid"], s["payment"]) == ("live", True, None)
    assert _transit(db, sid) == 0 and _refunds() == []
    assert len(db.scalars(select(LedgerTransaction).where(LedgerTransaction.kind == "charge")).all()) == 1
    assert _publish(client, owner, sid).status_code == 409
    _sound(db)


def test_a_wallet_balance_is_left_alone(client, db, make_user):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    _fund(db, owner.id, 900)
    _pay(client, db, _page(client, db, owner, sid))
    assert _survey(client, owner, sid)["status"] == "live"
    from agora.modules.payments import api as pay

    assert pay.get_or_create_wallet(db, "user", owner.id, "CAD")["balance_minor"] == 900


def test_refused_ad_goes_back_to_the_card_once(client, db, make_user):
    owner, mod = _old(make_user, "owner"), _old(make_user, "mod")
    sid = _draft(client, owner, sponsored=True, sponsor_name="Lab Co")
    _pay(client, db, _page(client, db, owner, sid))
    assert _survey(client, owner, sid)["status"] == "in_review"
    r = client.post(f"/v1/surveys/{sid}/review", headers=auth(mod, "moderator"),
                    json={"decision": "reject", "reason": "illegal", "note": "Offers something unlawful."})
    assert r.status_code == 200, r.text
    _run(db)
    assert _refunds() == [500] and _transit(db, sid) == 0
    c = db.scalars(select(Checkout)).one()
    assert (c.status, c.refunded_minor) == ("refunded", 500)
    # the partner's own message about the same refund changes nothing
    assert event(client, c, "refunded", "r1", 500).status_code == 200
    orders.settle_orders(db, utcnow() + timedelta(days=9))
    _run(db)
    assert _refunds() == [500] and _transit(db, sid) == 0
    _sound(db)


@pytest.mark.parametrize("how", ["close", "delete", "remove"])
def test_an_ad_that_never_ran_is_refunded(client, db, make_user, how):
    owner, mod = _old(make_user, "owner"), _old(make_user, "mod")
    sid = _draft(client, owner, sponsored=True, sponsor_name="Lab Co")
    _pay(client, db, _page(client, db, owner, sid))
    if how == "close":
        r = client.post(f"/v1/surveys/{sid}/close", headers=auth(owner))
    elif how == "delete":
        r = client.delete(f"/v1/surveys/{sid}", headers=auth(owner))
    else:
        r = client.post(f"/v1/surveys/{sid}/moderate", json={"action": "remove"}, headers=auth(mod, "moderator"))
    assert r.status_code < 300, r.text
    _run(db)
    assert _refunds() == [500] and _transit(db, sid) == 0
    _sound(db)


def test_a_removed_ad_paid_from_a_wallet_is_refunded_to_it(client, db, make_user):
    from agora.modules.payments import api as pay

    owner, mod = _old(make_user, "owner"), _old(make_user, "mod")
    sid = _draft(client, owner, sponsored=True, sponsor_name="Lab Co")
    _fund(db, owner.id)
    assert _publish(client, owner, sid, "wallet").status_code == 200
    r = client.post(f"/v1/surveys/{sid}/moderate", json={"action": "remove"}, headers=auth(mod, "moderator"))
    assert r.status_code == 200
    db.expire_all()
    assert pay.get_or_create_wallet(db, "user", owner.id, "CAD")["balance_minor"] == 500


def test_a_payment_for_a_deleted_draft_goes_back(client, db, make_user):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    c = _page(client, db, owner, sid)
    assert client.delete(f"/v1/surveys/{sid}", headers=auth(owner)).status_code == 204
    _run(db)
    assert db.get(Checkout, c.id).status == "expired"
    _pay(client, db, c)  # it was paid in the same moment
    assert _refunds() == [500] and _transit(db, sid) == 0
    _sound(db)


def test_a_payment_after_the_account_was_deleted_goes_back(client, db, make_user):
    from agora.modules.surveys import api

    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    c = _page(client, db, owner, sid)
    api.delete_user_data(db, owner.id)
    db.commit()
    _pay(client, db, c)
    assert _refunds() == [500] and db.get(Survey, sid) is None


def test_a_suspended_owner_gets_the_money_back_not_a_live_survey(client, db, make_user):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    c = _page(client, db, owner, sid)
    owner.status = "suspended"
    db.commit()
    _pay(client, db, c)
    assert db.get(Survey, sid).status == "draft" and _refunds() == [500]


def test_a_draft_that_can_no_longer_be_published_is_refunded_and_explained(client, db, make_user):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    c = _page(client, db, owner, sid)
    client.patch(f"/v1/surveys/{sid}", json={"consent_text": ""}, headers=auth(owner))
    _pay(client, db, c)
    assert _survey(client, owner, sid)["status"] == "draft" and _refunds() == [500]
    assert "surveys.payment_returned" in _kinds(client, owner)


def test_paid_by_wallet_while_the_page_was_open(client, db, make_user):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    c = _page(client, db, owner, sid)
    _fund(db, owner.id)
    assert _publish(client, owner, sid, "wallet").json()["status"] == "live"
    _run(db)
    assert db.get(Checkout, c.id).status == "expired"
    _pay(client, db, c)
    assert _refunds() == [500] and _survey(client, owner, sid)["status"] == "live"
    _sound(db)


def test_the_price_that_was_shown_stands(client, db, make_user, monkeypatch):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    c = _page(client, db, owner, sid)
    monkeypatch.setenv("AGORA_SURVEYS_PRICE_MINOR", "900")
    _pay(client, db, c)
    assert _survey(client, owner, sid)["status"] == "live" and _refunds() == []


def test_switching_to_a_dearer_kind_cannot_ride_on_the_old_price(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_SURVEYS_AD_PRICE_MINOR", "5000")
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    c = _page(client, db, owner, sid)
    client.patch(f"/v1/surveys/{sid}", json={"sponsored": True, "sponsor_name": "Lab Co"}, headers=auth(owner))
    _pay(client, db, c)
    assert _survey(client, owner, sid)["status"] == "draft" and _refunds() == [500]


def test_two_pages_paid_one_goes_back(client, db, make_user, monkeypatch):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    first = _page(client, db, owner, sid)
    monkeypatch.setattr(orders, "REUSE", timedelta(0))
    second = _page(client, db, owner, sid)
    assert first.id != second.id
    _pay(client, db, first)
    _pay(client, db, second, "p2")
    assert _survey(client, owner, sid)["status"] == "live" and _refunds() == [500] and _transit(db, sid) == 0
    _sound(db)


def test_money_nobody_used_is_offered_again_then_sent_back(client, db, make_user, monkeypatch):
    from agora.modules.surveys import billing

    owner = _old(make_user, "owner")
    lost, never = _draft(client, owner), _draft(client, owner)
    pages = [_page(client, db, owner, sid) for sid in (lost, never)]
    real = billing.card_paid
    monkeypatch.setattr(billing, "card_paid", lambda *a: None)  # the message to the surveys module went missing
    for i, c in enumerate(pages):
        _pay(client, db, c, f"p{i}")
    assert _survey(client, owner, lost)["status"] == "draft"
    monkeypatch.setattr(billing, "card_paid", lambda d, sid, p: real(d, sid, p) if sid == lost else None)
    orders.settle_orders(db)
    db.commit()
    _run(db)
    assert _survey(client, owner, lost)["status"] == "live" and _refunds() == []
    orders.settle_orders(db, utcnow() + timedelta(hours=25))
    _run(db)
    assert _refunds() == [500] and _transit(db, never) == 0
    _sound(db)


def test_a_refund_the_partner_did_not_answer_is_not_debited_and_is_retried(client, db, make_user, monkeypatch):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    c = _page(client, db, owner, sid)
    client.delete(f"/v1/surveys/{sid}", headers=auth(owner))
    fake = get_provider("fake")
    real = fake.refund
    monkeypatch.setattr(fake, "refund", lambda **k: (_ for _ in ()).throw(RuntimeError("down")))
    _pay(client, db, c)
    assert _refunds() == [] and _transit(db, sid) == 500 and db.get(Checkout, c.id).status == "paid"
    monkeypatch.setattr(fake, "refund", real)
    for row in db.scalars(select(sideeffects.SideEffect).where(sideeffects.SideEffect.status == "pending")):
        row.next_attempt_at = utcnow() - timedelta(minutes=1)
    db.commit()
    _run(db)
    assert _refunds() == [500] and _transit(db, sid) == 0


def test_a_disputed_payment_is_left_to_the_card_network(client, db, make_user):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner, sponsored=True, sponsor_name="Lab Co")
    c = _page(client, db, owner, sid)
    _pay(client, db, c)
    event(client, c, "dispute_debit", "d1", 500, detail="dp_1:needs_response")
    assert client.post(f"/v1/surveys/{sid}/close", headers=auth(owner)).status_code == 200
    _run(db)
    assert _refunds() == [] and _transit(db, sid) == 0
    _sound(db)


def test_payments_start_on_the_website(client, db, make_user, monkeypatch):
    from agora.modules.payments import api as pay

    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    _fund(db, owner.id)
    for headers in (PHONE, {"X-Agora-Client": "ios"}, {"X-Agora-Client": "Android"}):
        for how in ("card", "wallet"):
            r = _publish(client, owner, sid, how, **headers)
            assert r.status_code == 403 and "website" in r.json()["detail"], r.text
        w = pay.get_or_create_wallet(db, "user", owner.id, "CAD")["wallet_id"]
        r = client.post(f"/v1/payments/wallets/{w}/checkout", json={"amount_minor": 1000, "method": "card"},
                        headers={**auth(owner), **headers})
        assert r.status_code == 403, r.text
    assert db.scalars(select(Checkout)).all() == []
    monkeypatch.setenv("AGORA_SURVEYS_PRICE_MINOR", "0")
    assert _publish(client, owner, sid, "wallet", **PHONE).status_code == 200  # free: nothing to pay


def test_nobody_else_can_see_or_pay_into_the_order(client, db, make_user):
    owner, other = _old(make_user, "owner"), _old(make_user, "other")
    sid = _draft(client, owner)
    c = _page(client, db, owner, sid)
    assert client.get(f"/v1/payments/checkouts/{c.id}", headers=auth(owner)).json()["purpose"] == f"surveys:{sid}"
    for u in (owner, other):
        assert client.get(f"/v1/payments/wallets/{c.wallet_id}/ledger", headers=auth(u)).status_code == 403
        r = client.post(f"/v1/payments/wallets/{c.wallet_id}/checkout", headers=auth(u),
                        json={"amount_minor": 1000, "method": "card"})
        assert r.status_code == 403
    assert client.get(f"/v1/payments/checkouts/{c.id}", headers=auth(other)).status_code == 404


def test_a_price_below_the_card_minimum_is_not_rounded_up(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_SURVEYS_PRICE_MINOR", "20")
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    r = _publish(client, owner, sid)
    assert r.status_code == 400 and "wallet" in r.json()["detail"]


def test_a_paid_page_whose_message_is_late_publishes_on_the_next_try(client, db, make_user, monkeypatch):
    from agora.modules.surveys import billing

    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    c = _page(client, db, owner, sid)
    monkeypatch.setattr(billing, "card_paid", lambda *a: None)
    _pay(client, db, c)
    assert _publish(client, owner, sid, "wallet").json()["status"] == "live"
    assert _transit(db, sid) == 0
