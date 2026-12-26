"""Card payments that arrive late, twice, short, elsewhere; the payment page; the identity check; the time-out job."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core.errors import Conflict
from agora.core.ids import utcnow
from agora.modules.escrow import payout, rules, service, settlement, webhooks
from tests.escrow import flow
from tests.escrow.flow import calls, cfg, delivered, funded, hold, hook, pay, signed, states


@pytest.fixture(autouse=True)
def _defaults():
    cfg()


@pytest.fixture
def two(make_user):
    return make_user(), make_user()


def test_the_buyer_can_open_the_payment_page_again(db, two):
    did = signed(db, *two)
    first, again = (service.fund(db, did, two[0].id) for _ in range(2))
    assert first["checkout_url"] == again["checkout_url"] and len(calls("create_hold")) == 1


def test_payment_after_cancelling_goes_back_once(db, two):
    did = signed(db, *two)
    service.fund(db, did, two[0].id)
    ref = hold(db, did)
    service.cancel(db, did, two[1].id, "found someone else")
    pay(db)
    assert calls("cancel_hold") == [{"hold_ref": ref}]  # the page is closed at the partner
    for _ in range(3):
        hook(db, "funded", ref)
        pay(db)
    assert [r["amount_minor"] for r in calls("refund")] == [1000]
    assert service.get_deal(db, did).state == "cancelled"


def test_a_failed_card_payment_tells_the_buyer_and_can_be_repeated(db, two):
    did = signed(db, *two)
    service.fund(db, did, two[0].id)
    for _ in range(2):
        hook(db, "funding_failed", hold(db, did), event_id="e1")
    assert len(flow.told(db, two[0], "escrow_funding_failed")) == 1
    assert service.fund(db, did, two[0].id)["checkout_url"]


def test_events_out_of_order_and_unknown_ones(db, two):
    did = delivered(db, *two)
    ref = hold(db, did)
    assert hook(db, "funding_failed", ref, event_id="late")["state"] == "in_progress"
    assert hook(db, "funded", ref)["state"] == "in_progress"
    assert hook(db, "customer.created", None) == {"ignored": "customer.created"}


@pytest.mark.parametrize("wrong,why", [({"amount_minor": 900}, "less"), ({"currency": "EUR"}, "currency"),
                                       ({"account": "acct_other"}, "account")])
def test_held_money_that_cannot_carry_the_deal_is_only_sent_back(db, make_user, two, wrong, why):
    did = signed(db, *two)
    service.onboard_seller(db, did, two[1].id, "CA", "https://e.test/a", "https://e.test/b")
    service.fund(db, did, two[0].id)
    hook(db, "funded", hold(db, did), **wrong)
    assert service.get_deal(db, did).state == "funding_held"
    with pytest.raises(Conflict, match=why):
        webhooks.review_funding(db, did, make_user().id, True)
    webhooks.review_funding(db, did, make_user().id, False)
    pay(db)
    assert [r["amount_minor"] for r in calls("refund")] == [wrong.get("amount_minor", 1000)]
    assert service.get_deal(db, did).state == "accepted" and service.fund(db, did, two[0].id)["checkout_url"]


def test_too_much_money_is_accepted_and_the_surplus_returned(db, make_user, two):
    did = signed(db, *two)
    service.fund(db, did, two[0].id)
    hook(db, "funded", hold(db, did), amount_minor=1250)
    webhooks.review_funding(db, did, make_user().id, True)
    pay(db)
    assert service.get_deal(db, did).state == "funded" and [r["amount_minor"] for r in calls("refund")] == [250]


def test_the_identity_check_of_an_account_counts_for_its_next_deal(db, two):
    cfg(kyc_threshold_minor=500)
    a, b = two
    did = signed(db, a, b)
    service.onboard_seller(db, did, b.id, "CA", "https://e.test/a", "https://e.test/b")
    hook(db, "account_ready", None, account=service.get_deal(db, did).seller_account)
    later = signed(db, a, b)
    service.onboard_seller(db, later, b.id, "CA", "https://e.test/a", "https://e.test/b")
    assert not service.get_deal(db, later).kyc_cleared
    service.fund(db, later, a.id)
    hook(db, "funded", hold(db, later))
    ms = flow.steps(db, later)[0]
    service.deliver(db, later, ms.id, b.id)
    settlement.approve_release(db, later, ms.id, a.id)
    pay(db)
    assert states(db, later) == ["released"]


def test_a_client_key_cannot_touch_the_servers_own_keys(db, two):
    did = delivered(db, *two, amounts=(600, 400))
    first, second = flow.steps(db, did)
    settlement.approve_release(db, did, first.id, two[0].id, f"release:{second.id}")
    pay(db)
    assert states(db, did) == ["released", "delivered"]
    settlement.approve_release(db, did, second.id, two[0].id, "x" * 5000)
    pay(db)
    assert states(db, did) == ["released", "released"] and len(calls("release")) == 2


# --- the job ------------------------------------------------------------------------------------------
def test_one_broken_deal_does_not_stop_the_others(db, two, monkeypatch):
    bad, good = delivered(db, *two), delivered(db, *two)
    real = rules._tick_deal

    def tick(db, deal_id, now):
        if deal_id == bad:
            raise RuntimeError("broken row")
        return real(db, deal_id, now)

    monkeypatch.setattr(rules, "_tick_deal", tick)
    acts = rules.tick(db, utcnow() + timedelta(days=5))
    assert [a["deal_id"] for a in acts if a.get("action") == "timeout_release"] == [good]


def test_silence_pays_once_after_one_reminder(db, two):
    did = delivered(db, *two)
    for hours in (1, 60, 61, 73, 74):
        rules.tick(db, utcnow() + timedelta(hours=hours))
        pay(db)
    assert len(flow.told(db, two[0], "escrow_review_ends")) == 1
    assert states(db, did) == ["released"] and len(calls("release")) == 1


def test_a_failed_automatic_check_is_not_paid_by_silence_and_can_be_corrected(db, two):
    a, b = two
    want = "a" * 64
    did = funded(db, a, b, milestones=[{"amount_minor": 1000, "condition": "hash_match", "params": {"sha256": want}}])
    ms = flow.steps(db, did)[0]
    service.deliver(db, did, ms.id, b.id, ["b" * 64])
    rules.tick(db, utcnow() + timedelta(days=30))
    assert states(db, did) == ["delivered"]
    service.deliver(db, did, ms.id, b.id, [want])
    rules.release_on_check(db, did, ms.id, b.id)
    pay(db)
    assert states(db, did) == ["released"]


def test_time_outs_wait_during_a_dispute_and_with_the_switch(db, two, monkeypatch):
    did = delivered(db, *two)
    settlement.open_dispute(db, did, two[0].id, "not what we agreed")
    assert not rules.tick(db, utcnow() + timedelta(days=365)) and states(db, did) == ["delivered"]
    other = delivered(db, *two)
    from agora.modules.escrow import killswitch

    monkeypatch.setattr(killswitch, "payments_paused", lambda db: True)
    assert rules.tick(db, utcnow() + timedelta(days=5)) == [] and states(db, other) == ["delivered"]


def test_failed_payout_is_retried_to_the_same_place(db, two):
    did = delivered(db, *two)
    ms = flow.steps(db, did)[0]
    settlement.approve_release(db, did, ms.id, two[0].id)
    pay(db)
    ref = calls("release")[0]["ref"]
    hook(db, "release_failed", None, object_id=ref, status="failed", event_id="p1")
    assert states(db, did) == ["payout_failed"]
    payout.retry(db, did, ms.id, two[1].id)
    pay(db)
    sent = calls("release")
    assert len(sent) == 2 and sent[0]["to"] == sent[1]["to"] and states(db, did) == ["released"]
    hook(db, "release_failed", None, object_id=ref, status="failed", event_id="p1")  # replay of the first failure
    assert states(db, did) == ["released"] and service.get_deal(db, did).state == "closed"
