"""An AI agent's allowance around a deal: both versions of the passport module, and the amount goes back when the deal
comes to nothing."""
import sys
import types

import pytest

from agora.core import sideeffects
from agora.core.errors import Conflict, Forbidden, NotFound
from agora.modules.escrow import agentspend, api, holds, service, settlement

from . import flow


@pytest.fixture(autouse=True)
def _production():
    flow.cfg()


class Passport:
    def __init__(self):
        self.asked, self.released = [], []


def _install(monkeypatch, book, **fns):
    import agora.modules.passport as pkg

    mod = types.ModuleType("agora.modules.passport.api")
    for name, fn in fns.items():
        setattr(mod, name, fn)
    monkeypatch.setitem(sys.modules, "agora.modules.passport.api", mod)
    monkeypatch.setattr(pkg, "api", mod, raising=False)
    return book


@pytest.fixture
def new(monkeypatch):
    """The signature of the coming version: `currency` keyword, a `spend_id` in the answer, `release_spend`."""
    book = Passport()

    def authorize_spend(db, agent_id, amount_minor, purpose, counterparty_id, approval_id=None, currency=None):
        book.asked.append((agent_id, amount_minor, purpose, currency))
        ok = amount_minor <= 1000
        return {"allowed": ok, "reason": "", "needs_human": not ok, **({"spend_id": f"sp{len(book.asked)}"} if ok else {"approval_id": "ap1"})}

    def release_spend(db, spend_id):
        book.released.append(spend_id)
        return book.released.count(spend_id) == 1

    return _install(monkeypatch, book, authorize_spend=authorize_spend, release_spend=release_spend)


@pytest.fixture
def old(monkeypatch):
    book = Passport()

    def authorize_spend(db, agent_id, amount_minor, purpose, counterparty_id, approval_id=None):
        book.asked.append((agent_id, amount_minor, purpose))
        return {"allowed": True, "reason": "", "needs_human": False}

    return _install(monkeypatch, book, authorize_spend=authorize_spend)


@pytest.fixture
def world(make_user):
    owner, seller = make_user(), make_user()
    return owner, seller, make_user(is_agent=True, owner_user_id=owner.id)


def _draft(db, world, amount=800):
    _owner, seller, bot = world
    return api.create_deal(db, bot.id, seller.id, "t", [{"amount_minor": amount}], purpose="dataset", agent_id=bot.id)["id"]


def test_the_new_passport_gets_the_currency_and_its_spend_id_is_kept(db, world, new):
    did = _draft(db, world)
    assert new.asked == [(world[2].id, 800, "escrow:dataset:USD", "USD")]
    assert service.get_deal(db, did).meta["agent_spend"] == {"id": "sp1"}
    flow.pay(db)
    assert new.released == []  # the deal is alive


def test_a_refusal_names_the_pending_approval(db, world, new):
    with pytest.raises(agentspend.AgentNeedsHuman) as e:
        _draft(db, world, 5000)
    assert e.value.approval_id == "ap1"


def test_the_old_passport_still_works(db, world, old):
    did = _draft(db, world)
    assert old.asked == [(world[2].id, 800, "escrow:dataset:USD")]
    assert "agent_spend" not in service.get_deal(db, did).meta
    service.cancel(db, did, world[0].id)
    flow.pay(db)
    assert service.get_deal(db, did).state == "cancelled"


def test_an_answer_that_is_not_a_clear_yes_is_a_no(db, world, monkeypatch):
    _install(monkeypatch, None, authorize_spend=lambda *a: {"allowed": "maybe"})
    with pytest.raises(Forbidden):
        _draft(db, world)


@pytest.mark.parametrize("how", ["cancel", "cancel_draft", "system", "left"])
def test_a_cancelled_deal_gives_the_amount_back_once(db, world, new, how):
    owner, _seller, _bot = world
    did = _draft(db, world)
    if how == "left":
        api.delete_user_data(db, owner.id)
    elif how == "system":
        api.cancel(db, did, None)
    else:
        getattr(api, how)(db, did, owner.id)
        getattr(api, how)(db, did, owner.id)
    flow.pay(db)
    flow.pay(db)
    assert service.get_deal(db, did).state == "cancelled" and new.released == ["sp1"]


def _funded_by_agent(db, world):
    owner, seller, _bot = world
    did = _draft(db, world)
    service.propose(db, did, owner.id)
    service.sign(db, did, owner.id)
    service.sign(db, did, seller.id)
    service.fund(db, did, owner.id)
    flow.hook(db, "funded", flow.hold(db, did), event_id=f"ev_{did}")
    return did


def test_a_refunded_deal_gives_the_amount_back(db, world, new):
    did = _funded_by_agent(db, world)
    api.refund_milestone(db, did, flow.steps(db, did)[0].id)
    assert new.released == []  # not before the partner did it
    flow.pay(db)
    flow.pay(db)
    assert service.get_deal(db, did).state == "closed" and new.released == ["sp1"]


def test_a_paid_deal_keeps_the_amount_spent(db, world, new):
    did = _funded_by_agent(db, world)
    ms = flow.steps(db, did)[0]
    service.deliver(db, did, ms.id, world[1].id, note="done")
    settlement.approve_release(db, did, ms.id, world[0].id)
    flow.pay(db)
    assert service.get_deal(db, did).state == "closed" and new.released == []


def test_a_passport_that_is_down_is_asked_again(db, world, new, monkeypatch):
    did = _draft(db, world)
    from agora.core.release_gate import FeatureUnavailable
    from agora.modules.passport import api as passport

    good = passport.release_spend

    def off(db, spend_id):
        raise FeatureUnavailable("passport")

    monkeypatch.setattr(passport, "release_spend", off)
    service.cancel(db, did, world[0].id)  # the deal ends all the same
    flow.pay(db)
    row = db.query(sideeffects.SideEffect).filter_by(kind=agentspend.RELEASE_KIND).one()
    assert (row.status, row.attempts, new.released) == ("pending", 0, [])
    monkeypatch.setattr(passport, "release_spend", good)
    row.next_attempt_at = row.created_at
    flow.pay(db)
    assert row.status == "done" and new.released == ["sp1"]


# --- cancel_draft ------------------------------------------------------------------------------------
def test_cancel_draft_is_for_drafts_and_the_people_in_them(db, make_user):
    buyer, seller, other = make_user(), make_user(), make_user()
    did = api.create_deal(db, buyer.id, seller.id, "t", [{"amount_minor": 500}])["id"]
    with pytest.raises(NotFound):
        api.cancel_draft(db, did, other.id)
    service.propose(db, did, buyer.id)
    with pytest.raises(Conflict):
        api.cancel_draft(db, did, buyer.id)
    assert service.get_deal(db, did).state == "proposed"
    second = api.create_deal(db, buyer.id, seller.id, "t", [{"amount_minor": 500}])["id"]
    assert api.cancel_draft(db, second, seller.id)["state"] == "cancelled"
    assert api.cancel_draft(db, second, seller.id)["state"] == "cancelled"
    assert flow.told(db, seller, "escrow_cancelled") == [] and flow.told(db, buyer, "escrow_cancelled") == []


# --- a payment that goes back, but does not arrive ---------------------------------------------------
def _cancelled_late(db, make_user):
    """The buyer paid just as the deal was cancelled: the payment goes back."""
    buyer, seller = make_user(), make_user()
    did = flow.signed(db, buyer, seller)
    service.fund(db, did, buyer.id)
    ref = flow.hold(db, did)
    service.cancel(db, did, seller.id)
    flow.hook(db, "funded", ref, event_id="late")
    flow.pay(db)
    refund = flow.calls("refund")[-1]
    return buyer, did, refund["ref"]


def _failed(db):
    from agora.modules.escrow import returns

    return returns.failed(db)


def test_a_refund_that_fails_later_waits_for_staff_and_can_be_sent_again(client, db, make_user):
    admin = make_user(is_admin=True)
    buyer, did, ref = _cancelled_late(db, make_user)
    assert _failed(db) == []
    for n in range(2):  # delivered twice
        flow.hook(db, "refund_updated", None, object_id=ref, status="failed", event_id=f"f{n}")
    db.commit()
    [(row, _deal)] = _failed(db)
    assert row.amount_minor == 1000 and len(flow.told(db, buyer, "escrow_refund_failed")) == 1
    assert len(flow.told(db, admin, "escrow_staff_refund_failed")) == 1
    q = client.get("/v1/escrow/staff/queue", headers=flow.auth(admin, "admin")).json()["refunds"]
    assert [(r["refund_id"], r["deal_id"], r["amount_minor"]) for r in q] == [(row.id, did, 1000)]
    path = f"/v1/escrow/staff/refunds/{row.id}"
    body = {"action": "again", "note": "the bank says try again"}
    assert client.post(path, json=body, headers=flow.auth(buyer)).status_code == 403
    before = len(flow.calls("refund"))
    assert client.post(path, json=body, headers=flow.auth(admin, "admin")).status_code == 200
    assert client.post(path, json=body, headers=flow.auth(admin, "admin")).status_code == 409
    flow.pay(db)
    assert len(flow.calls("refund")) == before + 1 and flow.calls("refund")[-1]["ref"] != ref
    db.expire_all()
    assert _failed(db) == []
    # the second one fails too: a new decision, and this time it is settled by hand
    flow.hook(db, "refund_updated", None, object_id=flow.calls("refund")[-1]["ref"], status="failed", event_id="f9")
    db.commit()
    [(row2, _)] = _failed(db)
    assert row2.attempt == 2
    r = client.post(f"/v1/escrow/staff/refunds/{row2.id}", json={"action": "by_hand", "note": "bank transfer 12"},
                    headers=flow.auth(admin, "admin"))
    assert r.status_code == 200 and r.json()["status"] == "settled"
    db.expire_all()
    assert _failed(db) == [] and len(flow.calls("refund")) == before + 1
    seen = client.get(f"/v1/escrow/deals/{did}/audit", headers=flow.auth(buyer)).text
    assert "refund_failed" in seen and "bank transfer 12" not in seen


def test_a_refund_order_that_died_on_the_way_reaches_staff(db, make_user, monkeypatch):
    from datetime import timedelta

    from agora.core.ids import utcnow
    from agora.modules.escrow import providers

    def down(*a, **k):
        raise RuntimeError("partner down")

    monkeypatch.setattr(type(providers.get_card_provider()), "refund", down)
    buyer, seller = make_user(), make_user()
    did = flow.signed(db, buyer, seller)
    service.fund(db, did, buyer.id)
    ref = flow.hold(db, did)
    service.cancel(db, did, seller.id)
    flow.hook(db, "funded", ref, event_id="late")
    flow.pay(db)
    later = utcnow() + timedelta(hours=7)
    api.tick(db, later)
    assert _failed(db) == []  # the outbox is still trying
    job = db.query(sideeffects.SideEffect).filter_by(kind=holds.REFUND_KIND).one()
    job.status = "dead"
    db.flush()
    api.tick(db, later)
    assert [d.id for _r, d in _failed(db)] == [did]
