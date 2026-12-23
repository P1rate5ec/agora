"""A passport spend reservation must go back to the allowance windows when the deal never pays out."""
from datetime import timedelta

import pytest

from agora.core.ids import utcnow
from agora.modules.passport import allowance
from agora.modules.passport.models import SpendRecord
from agora.modules.secondopinion import api, service
from agora.modules.secondopinion.models import Escalation
from tests.secondopinion.test_ladder import Q, _expert

PRICE = 1000


@pytest.fixture
def paid(db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_SECONDOPINION_PAID", "1")
    from agora.modules.agents import runtime

    alice, ex1 = make_user("Alice"), make_user("Ex1")
    agent = runtime.create_agent(db, "personal", "Helper", owner_user_id=alice.id)
    _expert(db, ex1, price=PRICE)
    allowance.set_allowance(db, alice.id, agent.id, per_tx_minor=PRICE, per_day_minor=PRICE, per_month_minor=5 * PRICE,
                            purposes=["secondopinion"], counterparties=None, currency="USD")
    return alice, ex1, agent


def used(db, alice, agent) -> int:
    return allowance.get_allowance(db, alice.id, agent.id)["spent_today_minor"]


def claimed(db, paid) -> Escalation:
    alice, ex1, agent = paid
    st = api.escalate(db, alice.id, Q, "agent", None, agent_id=agent.user_id, max_price_minor=PRICE)
    api.claim(db, st["id"], ex1.id, agree_confidentiality=True)
    esc = db.get(Escalation, st["id"])
    assert esc.payment_state == "deal_created" and esc.spend_id and used(db, alice, agent) == PRICE
    return esc


def test_cancel_gives_the_reservation_back(db, paid):
    alice, _ex, agent = paid
    esc = claimed(db, paid)
    spend_id = esc.spend_id
    service.cancel(db, esc.id, alice.id)
    assert esc.spend_id is None and used(db, alice, agent) == 0
    assert db.get(SpendRecord, spend_id).released is True
    # idempotent: a second pass changes nothing
    from agora.modules.secondopinion import payment

    assert payment.release_reservation(db, esc, "again") is False
    assert used(db, alice, agent) == 0


def test_claim_no_show_and_expiry_give_the_reservation_back(db, paid):
    alice, _ex, agent = paid
    esc = claimed(db, paid)
    service.advance(db, esc, utcnow() + timedelta(minutes=121))  # no answer in time -> back to experts, then expired
    assert esc.claimed_by is None and esc.spend_id is None and used(db, alice, agent) == 0
    assert esc.state in ("experts", "expired")


def test_rejecting_the_answer_gives_the_reservation_back(db, paid):
    alice, ex1, agent = paid
    esc = claimed(db, paid)
    api.answer(db, esc.id, ex1.id, "an answer")
    api.accept(db, esc.id, alice.id, False, "not useful")
    assert esc.state == "rejected" and esc.spend_id is None and used(db, alice, agent) == 0


def test_accepting_keeps_the_reservation_as_real_spend(db, paid):
    alice, ex1, agent = paid
    esc = claimed(db, paid)
    api.answer(db, esc.id, ex1.id, "an answer")
    api.accept(db, esc.id, alice.id, True)
    assert esc.state == "accepted" and esc.spend_id and used(db, alice, agent) == PRICE


def test_a_deal_cancelled_or_refunded_later_gives_the_reservation_back(db, paid):
    alice, _ex, agent = paid
    esc = claimed(db, paid)
    esc.deal_id = esc.deal_id or "deal_x"
    db.flush()
    from agora.modules.secondopinion import handlers

    handlers.on_cancelled(db, {"deal_id": esc.deal_id})
    assert esc.spend_id is None and used(db, alice, agent) == 0
    handlers.on_refunded(db, {"deal_id": esc.deal_id})  # nothing left to give back
    handlers.on_settled(db, {"deal_id": esc.deal_id, "state": "refunded"})
    assert used(db, alice, agent) == 0


def test_requester_deletion_gives_the_reservation_back(db, paid):
    alice, _ex, agent = paid
    esc = claimed(db, paid)
    api.delete_user_data(db, alice.id)
    assert esc.state == "cancelled" and esc.spend_id is None and used(db, alice, agent) == 0
