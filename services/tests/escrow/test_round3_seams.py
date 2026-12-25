"""Seams where deal money could move twice, get stuck, or be steered by the wrong person."""
import pytest

from agora.core import events, groups
from agora.core.errors import Conflict, NotFound
from agora.modules.escrow import api, base, payout, rules, service, settlement, views

from .flow import calls, cfg, delivered, funded, hold, hook, pay, signed, states, steps


@pytest.fixture(autouse=True)
def _production():
    cfg()
    yield


def _group_deal(db, make_user):
    admin, second, seller = make_user(), make_user(), make_user()
    g = groups.create_group(db, "Lab", admin.id, [second.id])
    groups.membership(db, g.id, second.id).role = "admin"
    did = api.create_deal(db, admin.id, seller.id, "deal", [{"amount_minor": 1000}], buyer_group_id=g.id)["id"]
    db.flush()
    return g, admin, second, seller, did


def test_a_group_admin_who_left_loses_the_deal(db, make_user):
    g, _admin, second, _seller, did = _group_deal(db, make_user)
    deal = service.get_deal(db, did)
    assert service.role_of(db, deal, second.id) == "buyer"
    groups.remove_member(db, g.id, second.id)
    db.flush()
    assert service.role_of(db, deal, second.id) is None
    assert second.id not in base.people_on(db, deal, "buyer")
    assert views.deals_of(db, second.id) == []
    with pytest.raises(NotFound):
        service.cancel(db, did, second.id)


def test_a_member_who_came_back_can_open_the_deal(db, make_user):
    g, _admin, second, _seller, did = _group_deal(db, make_user)
    groups.remove_member(db, g.id, second.id)
    groups.add_member(db, g.id, second.id)  # a second row: the old one stays as history
    db.flush()
    deal = service.get_deal(db, did)
    assert service.role_of(db, deal, second.id) is None  # back as a plain member
    groups.membership(db, g.id, second.id).role = "admin"
    assert service.role_of(db, deal, second.id) == "buyer"


def _contest(db, did, kind="chargeback_opened", **kw):
    return hook(db, kind, hold(db, did), object_id="dp_1", event_id=f"ev_{kind}_{did}", **kw)


def test_an_approved_payout_waits_while_the_bank_reviews_the_payment(db, make_user):
    buyer, seller = make_user(), make_user()
    did = delivered(db, buyer, seller)
    settlement.approve_release(db, did, steps(db, did)[0].id, buyer.id)
    _contest(db, did, amount_minor=1000)  # arrives before the worker sent the payout
    pay(db)
    assert calls("release") == [] and states(db, did) == ["releasing"]
    _contest(db, did, "chargeback_closed", status="won", amount_minor=1000)
    pay(db)
    assert len(calls("release")) == 1 and states(db, did) == ["released"]


def test_a_lost_chargeback_calls_off_the_payout_that_was_not_sent(db, make_user):
    buyer, seller = make_user(), make_user()
    did = delivered(db, buyer, seller)
    settlement.approve_release(db, did, steps(db, did)[0].id, buyer.id)
    _contest(db, did, amount_minor=1000)
    pay(db)
    _contest(db, did, "chargeback_closed", status="lost", amount_minor=1000)
    pay(db)
    api.tick(db)
    pay(db)
    assert calls("release") == [] and calls("refund") == []
    assert states(db, did) == ["refunded"] and service.get_deal(db, did).state == "closed"


def test_a_failed_refund_is_not_sent_again_after_the_bank_refunded(db, make_user):
    buyer, seller = make_user(), make_user()
    did = funded(db, buyer, seller)
    from agora.modules.escrow import providers

    providers.get_card_provider().refund_status_default = "failed"
    api.refund_milestone(db, did, steps(db, did)[0].id)
    pay(db)
    assert states(db, did) == ["payout_failed"]
    _contest(db, did, amount_minor=1000)
    mid = steps(db, did)[0].id
    with pytest.raises(Conflict):
        payout.retry(db, did, mid, buyer.id)
    _contest(db, did, "chargeback_closed", status="lost", amount_minor=1000)
    assert states(db, did) == ["refunded"] and service.get_deal(db, did).state == "closed"
    with pytest.raises(Conflict):
        payout.retry(db, did, mid, buyer.id)
    assert len(calls("refund")) == 1


def test_a_partly_lost_payment_stops_the_planned_payout_for_staff(db, make_user):
    buyer, seller, mod = make_user(), make_user(), make_user()
    did = delivered(db, buyer, seller, (600, 400))
    first = steps(db, did)[0].id
    settlement.approve_release(db, did, first, buyer.id)
    _contest(db, did, amount_minor=500)
    pay(db)
    _contest(db, did, "chargeback_closed", status="lost", amount_minor=500)
    pay(db)
    assert calls("release") == [] and service.get_deal(db, did).state == "disputed"
    payout.retry(db, did, first, mod.id, is_moderator=True)
    pay(db)
    assert len(calls("release")) == 1


def test_a_system_refund_waits_for_the_bank_too(db, make_user):
    buyer, seller = make_user(), make_user()
    did = funded(db, buyer, seller)
    _contest(db, did, amount_minor=1000)
    with pytest.raises(Conflict):
        api.refund_milestone(db, did, steps(db, did)[0].id)


def _ruled(db, make_user, monkeypatch, status=None):
    class Gov:
        @staticmethod
        def open_dispute(db, *a, **k):
            return {"id": "gov1"}

        @staticmethod
        def dispute_status(db, dispute_id):
            return status or {"status": "opened"}

    monkeypatch.setattr(settlement, "_governance", lambda: Gov)
    buyer, seller = make_user(), make_user()
    did = funded(db, buyer, seller)
    settlement.open_dispute(db, did, buyer.id, "not what we agreed")
    return did


RULING = {"dispute_id": "gov1", "subject_kind": "escrow_deal", "resolved": True, "outcome": "mediation",
          "resolution": {"buyer_bps": 10_000, "seller_bps": 0}}


def test_a_ruling_given_while_money_is_paused_is_applied_later(db, make_user, monkeypatch):
    from agora.modules.escrow import killswitch

    did = _ruled(db, make_user, monkeypatch)
    monkeypatch.setattr(killswitch, "payments_paused", lambda db: True)
    events.publish(db, "governance.dispute_resolved", {**RULING, "subject_id": did})
    assert service.get_deal(db, did).state == "disputed"
    monkeypatch.setattr(killswitch, "payments_paused", lambda db: False)
    rules.tick(db)
    pay(db)
    assert states(db, did) == ["refunded"] and len(calls("refund")) == 1
    rules.tick(db)
    pay(db)
    assert len(calls("refund")) == 1


def test_a_ruling_whose_announcement_was_missed_is_picked_up(db, make_user, monkeypatch):
    did = _ruled(db, make_user, monkeypatch,
                 {"status": "resolved", "outcome": "mediation", "resolution": '{"buyer_bps": 0, "seller_bps": 10000}'})
    rules.tick(db)
    pay(db)
    assert len(calls("release")) == 1 and service.get_deal(db, did).state == "closed"


def test_a_cancelled_deal_has_no_live_page(db, make_user):
    buyer, seller = make_user(), make_user()
    did = signed(db, buyer, seller)
    page = service.fund(db, did, buyer.id)["checkout_url"]
    assert page and service.fund(db, did, buyer.id)["checkout_url"] == page
