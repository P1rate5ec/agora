"""Disputes, agreements between the sides, requests for changes, and contested card payments."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import add_member, create_group
from agora.core.ids import utcnow
from agora.modules.escrow import agreement, api, dealcard, disputes, payout, rules, service, settlement, views
from agora.modules.escrow.models import EscrowDispute
from tests.escrow import flow
from tests.escrow.flow import calls, cfg, delivered, funded, hold, hook, pay, states


@pytest.fixture(autouse=True)
def _local_disputes(monkeypatch):
    """No governance: a dispute without an arbiter goes to staff."""
    cfg()

    def off():
        raise ImportError("off")

    monkeypatch.setattr(settlement, "_governance", off)


@pytest.fixture
def two(make_user):
    return make_user(), make_user()


# --- asking for changes ------------------------------------------------------------------------------------
def test_changes_give_the_seller_time_and_are_limited(db, two):
    a, b = two
    due = utcnow() + timedelta(hours=1)
    did = delivered(db, a, b, card={"delivery_deadline": due.isoformat(), "grace_hours": 0})
    ms = flow.steps(db, did)[0]
    with pytest.raises(BadRequest):
        service.request_changes(db, did, ms.id, a.id, "  ")
    with pytest.raises(Forbidden):
        service.request_changes(db, did, ms.id, b.id, "x")
    for n in range(3):
        service.request_changes(db, did, ms.id, a.id, f"missing part {n}")
        assert states(db, did) == ["pending"]
        rules.tick(db, utcnow() + timedelta(hours=70))  # past the first deadline, within the new window
        assert states(db, did) == ["pending"]
        service.deliver(db, did, ms.id, b.id, note="again")
    with pytest.raises(Conflict, match="dispute"):
        service.request_changes(db, did, ms.id, a.id, "one more")
    assert [c["note"] for c in ms.evidence["changes"]] == [f"missing part {n}" for n in range(3)]


def test_unanswered_changes_go_back_to_the_buyer(db, two):
    did = delivered(db, *two, card={"delivery_deadline": (utcnow() + timedelta(hours=1)).isoformat()})
    ms = flow.steps(db, did)[0]
    service.request_changes(db, did, ms.id, two[0].id, "missing")
    rules.tick(db, utcnow() + timedelta(days=30))
    pay(db)
    assert states(db, did) == ["refunded"]


# --- the case ------------------------------------------------------------------------------------------------
def test_both_sides_and_the_arbiter_read_the_case(db, make_user, two):
    a, b = two
    arb = make_user()
    did = delivered(db, a, b, arbiter=arb)
    settlement.open_dispute(db, did, a.id, "half is missing", ["c" * 64])
    disputes.add_note(db, did, b.id, "it is in the archive", ["d" * 64])
    with pytest.raises(NotFound):
        disputes.add_note(db, did, make_user().id, "hello")
    with pytest.raises(BadRequest):
        disputes.add_note(db, did, a.id, "x", ["nothex"])
    d = views.deal_view(db, service.get_deal(db, did), arb.id, "arbiter")["dispute"]
    assert [(n["role"], n["text"]) for n in d["notes"]] == [("buyer", "half is missing"), ("seller", "it is in the archive")]
    assert d["decider"] == "arbiter" and d["decide_by"] and not d["can_withdraw"]


def test_a_case_does_not_grow_without_end(db, two):
    did = delivered(db, *two)
    settlement.open_dispute(db, did, two[0].id, "no")
    for _ in range(disputes.MAX_NOTES - 1):
        disputes.add_note(db, did, two[0].id, "more")
    with pytest.raises(Conflict):
        disputes.add_note(db, did, two[0].id, "more")
    disputes.add_note(db, did, two[1].id, "the other side still can")


def test_taking_a_dispute_back_moves_the_time_limits(db, two):
    a, b = two
    did = delivered(db, a, b)
    before = rules.release_at(service.get_deal(db, did), flow.steps(db, did)[0])
    settlement.open_dispute(db, did, a.id, "no")
    ev = disputes.opened_event(db, service.get_deal(db, did))
    ev.created_at = utcnow() - timedelta(days=4)
    db.flush()
    with pytest.raises(Forbidden):
        disputes.withdraw_dispute(db, did, b.id)
    disputes.withdraw_dispute(db, did, a.id)
    deal = service.get_deal(db, did)
    moved = rules.release_at(deal, flow.steps(db, did)[0]) - before
    assert deal.state == "in_progress" and deal.dispute_id is None and moved >= timedelta(days=4)
    settlement.open_dispute(db, did, b.id, "now I do")  # a second dispute is its own case
    assert service.get_deal(db, did).state == "disputed"


def test_a_decided_dispute_cannot_be_taken_back(db, make_user, two):
    did = delivered(db, *two)
    d = settlement.open_dispute(db, did, two[0].id, "no")["dispute_id"]
    settlement.resolve_local(db, d, make_user().id, True, 5000, 5000)
    with pytest.raises(Conflict):
        disputes.withdraw_dispute(db, did, two[0].id)
    with pytest.raises(Conflict):
        settlement.resolve_local(db, d, make_user().id, True, 0, 10000)


# --- who decides ---------------------------------------------------------------------------------------------
def test_staff_step_in_only_when_the_arbiter_cannot(db, make_user, two):
    a, b = two
    arb, staff = make_user(), make_user()
    did = delivered(db, a, b, arbiter=arb)
    d = settlement.open_dispute(db, did, a.id, "no")["dispute_id"]
    with pytest.raises(Conflict, match="arbiter"):
        settlement.resolve_local(db, d, staff.id, True, 10000, 0)
    with pytest.raises(Conflict, match="arbiter"):
        settlement.assign_mediator(db, d, make_user().id, staff.id)
    rules.tick(db, utcnow() + timedelta(days=8))
    rules.tick(db, utcnow() + timedelta(days=9))
    assert len(flow.told(db, a, "escrow_arbiter_overdue")) == 1
    disputes.opened_event(db, service.get_deal(db, did)).created_at = utcnow() - timedelta(days=8)
    db.flush()
    settlement.resolve_local(db, d, staff.id, True, 10000, 0)
    pay(db)
    assert states(db, did) == ["refunded"] and calls("refund")[0]["amount_minor"] == 1000
    with pytest.raises(Conflict):
        dealcard.decide(db, did, arb.id, "pay_seller")  # too late: decided once


def test_an_arbiter_who_joined_a_side_cannot_decide(db, make_user, two):
    a, b = two
    arb = make_user()
    did = delivered(db, a, b, arbiter=arb)
    settlement.open_dispute(db, did, a.id, "no")
    from agora.modules.requests import api as requests_api

    real = requests_api.are_connected
    try:
        requests_api.are_connected = lambda db, x, y: {x, y} == {arb.id, b.id}
        with pytest.raises(Conflict, match="tie"):
            dealcard.decide(db, did, arb.id, "pay_seller")
        assert not disputes.arbiter_decides(db, service.get_deal(db, did))
    finally:
        requests_api.are_connected = real


def test_a_block_by_a_party_does_not_remove_the_arbiter(db, make_user, two):
    a, b = two
    arb = make_user()
    did = delivered(db, a, b, arbiter=arb)
    settlement.open_dispute(db, did, a.id, "no")
    from agora.modules.moderation import api as moderation

    real = moderation.is_blocked
    try:
        moderation.is_blocked = lambda db, x, y: arb.id in (x, y)
        dealcard.decide(db, did, arb.id, "split", 2500)
    finally:
        moderation.is_blocked = real
    pay(db)
    assert states(db, did) == ["split"]


def test_an_arbiter_can_step_down_and_staff_take_over(db, make_user, two):
    a, b = two
    arb = make_user()
    did = delivered(db, a, b, arbiter=arb)
    d = settlement.open_dispute(db, did, a.id, "no")["dispute_id"]
    dealcard.respond_arbiter(db, did, arb.id, False)
    settlement.resolve_local(db, d, make_user().id, True, 0, 10000)
    pay(db)
    assert service.get_deal(db, did).state == "closed"


def test_a_mediator_has_no_tie_and_is_a_person(db, make_user, two):
    a, b = two
    did = delivered(db, a, b)
    d = settlement.open_dispute(db, did, a.id, "no")["dispute_id"]
    friend, bot, kid = make_user(), make_user(is_agent=True, owner_user_id=make_user().id), make_user(adult_confirmed=False)
    g = create_group(db, "Lab", a.id)
    add_member(db, g.id, friend.id)
    for who in (a, b, friend, bot, kid):
        with pytest.raises(BadRequest):
            settlement.assign_mediator(db, d, who.id, "staff")
    ok = make_user()
    settlement.assign_mediator(db, d, ok.id, "staff")
    settlement.resolve_local(db, d, ok.id, False, 3333, 6667)
    pay(db)
    ms = flow.steps(db, did)[0].payout
    assert ms["buyer_refund"] + ms["seller_net"] + ms["fee"] == 1000


def test_with_governance_off_staff_get_the_case(db, two, monkeypatch):
    monkeypatch.undo()
    cfg()
    from agora.core import release

    monkeypatch.setattr(release, "is_running", lambda name: name != "governance")
    did = delivered(db, *two)
    out = settlement.open_dispute(db, did, two[0].id, "no")
    assert out["via"] == "local" and db.get(EscrowDispute, out["dispute_id"]) is not None


# --- agreements ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("bps,refund,state", [(10000, 1000, "refunded"), (0, 0, "split"), (3333, 333, "split")])
def test_both_sides_can_divide_the_money(db, two, bps, refund, state):
    a, b = two
    did = funded(db, a, b)
    agreement.propose_settlement(db, did, a.id, bps, "let us stop")
    offer = agreement.offer_of(service.get_deal(db, did))
    with pytest.raises(Forbidden):
        agreement.accept_settlement(db, did, a.id, offer["id"])
    for _ in range(2):  # a double click divides once
        agreement.accept_settlement(db, did, b.id, offer["id"])
        pay(db)
    assert states(db, did) == [state] and service.get_deal(db, did).state == "closed"
    assert sum(r["amount_minor"] for r in calls("refund")) == refund
    assert sum(r["amount_minor"] for r in calls("release")) == 1000 - refund


def test_an_offer_covers_only_what_was_open_when_it_was_made(db, two):
    a, b = two
    did = delivered(db, a, b, (600, 400))
    agreement.propose_settlement(db, did, b.id, 10000)
    offer = agreement.offer_of(service.get_deal(db, did))
    settlement.approve_release(db, did, flow.steps(db, did)[0].id, a.id)
    pay(db)
    with pytest.raises(Conflict, match="new offer"):
        agreement.accept_settlement(db, did, a.id, offer["id"])
    assert states(db, did) == ["released", "delivered"]
    with pytest.raises(Conflict):  # an offer that is gone or was replaced
        agreement.accept_settlement(db, did, a.id, "offer_x")


def test_an_agreement_ends_a_dispute_and_a_later_ruling_does_nothing(db, make_user, two):
    a, b = two
    arb = make_user()
    did = delivered(db, a, b, arbiter=arb)
    d = settlement.open_dispute(db, did, a.id, "no")["dispute_id"]
    agreement.propose_settlement(db, did, b.id, 5000)
    agreement.accept_settlement(db, did, a.id, agreement.offer_of(service.get_deal(db, did))["id"])
    pay(db)
    with pytest.raises(Conflict):
        dealcard.decide(db, did, arb.id, "refund_buyer")
    assert settlement.apply_resolution(db, d, {"buyer_bps": 10000, "seller_bps": 0})["state"] == "closed"
    pay(db)
    assert sum(r["amount_minor"] for r in calls("refund") + calls("release")) == 1000


def test_partly_paid_then_disputed_divides_only_the_rest(db, make_user, two):
    a, b = two
    did = delivered(db, a, b, (333, 333, 335))
    settlement.approve_release(db, did, flow.steps(db, did)[0].id, a.id)
    pay(db)
    d = settlement.open_dispute(db, did, a.id, "the rest is wrong")["dispute_id"]
    settlement.resolve_local(db, d, make_user().id, True, 5001, 4999)
    pay(db)
    assert states(db, did) == ["released", "split", "split"]
    assert sum(r["amount_minor"] for r in calls("refund") + calls("release")) == 1001


# --- the buyer's bank --------------------------------------------------------------------------------------------
def test_nothing_is_paid_while_the_bank_reviews_and_a_lost_case_ends_the_deal(db, two):
    a, b = two
    did = delivered(db, a, b)
    ms = flow.steps(db, did)[0]
    hook(db, "chargeback_opened", hold(db, did), object_id="dp1", amount_minor=1000)
    for act in (lambda: settlement.approve_release(db, did, ms.id, a.id),
                lambda: _accept_all(db, did, a, b)):
        with pytest.raises(Conflict, match="bank"), db.begin_nested():
            act()
    assert rules.tick(db, utcnow() + timedelta(days=60)) == []
    for _ in range(2):
        hook(db, "chargeback_closed", hold(db, did), object_id="dp1", amount_minor=1000, status="lost")
    hook(db, "chargeback_opened", hold(db, did), object_id="dp1", amount_minor=1000)  # out of order
    pay(db)
    assert states(db, did) == ["refunded"] and service.get_deal(db, did).state == "closed"
    assert not calls("refund") and not calls("release")  # the bank already moved the money


def _accept_all(db, did, a, b):
    agreement.propose_settlement(db, did, b.id, 10000)
    agreement.accept_settlement(db, did, a.id, agreement.offer_of(service.get_deal(db, did))["id"])


def test_a_won_case_lets_the_deal_go_on(db, two):
    did = delivered(db, *two)
    hook(db, "chargeback_opened", hold(db, did), object_id="dp1", amount_minor=1000)
    hook(db, "chargeback_closed", hold(db, did), object_id="dp1", status="won")
    settlement.approve_release(db, did, flow.steps(db, did)[0].id, two[0].id)
    pay(db)
    assert states(db, did) == ["released"]


def test_a_partial_loss_goes_to_staff(db, two):
    did = delivered(db, *two)
    hook(db, "chargeback_opened", hold(db, did), object_id="dp1", amount_minor=400)
    hook(db, "chargeback_closed", hold(db, did), object_id="dp1", amount_minor=400, status="lost")
    deal = service.get_deal(db, did)
    assert deal.state == "disputed" and db.get(EscrowDispute, deal.dispute_id).opened_by == "system"
    with pytest.raises(Forbidden):
        disputes.withdraw_dispute(db, did, two[0].id)
    assert payout.is_card(deal)


# --- escrow was switched off for a while (core/release_resume.py) --------------------------------------------------
def test_time_the_feature_was_off_is_nobodys_silence(db, two):
    now = utcnow()
    waiting = delivered(db, *two)  # the buyer could not look at it
    owed = funded(db, *two, card={"delivery_deadline": (now + timedelta(hours=1)).isoformat(), "grace_hours": 0})
    back = now + timedelta(days=120)
    api.on_switched_on(db, now, back)
    rules.tick(db, back)
    assert states(db, waiting) == ["delivered"] and states(db, owed) == ["pending"]
    rules.tick(db, back + timedelta(days=30))  # the usual time-outs still apply afterwards
    assert states(db, waiting) != ["delivered"] and states(db, owed) != ["pending"]
