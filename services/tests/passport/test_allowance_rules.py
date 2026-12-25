"""The allowance: currencies, windows, reservations and the path of a payment that needs the owner's yes."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core.ids import utcnow
from agora.modules.agents.models import Approval
from agora.modules.passport import api, purposes
from agora.modules.passport.models import SpendRecord
from tests.conftest import auth

from .helpers import V, allow, decide, mkagent, spend


@pytest.fixture
def world(client, make_user):
    o = make_user("Mara")
    return o, mkagent(client, o)


def get(client, o, a):
    return client.get(f"{V}/agents/{a['id']}/allowance", headers=auth(o)).json()


def inbox(client, o, waiting=False):
    return client.get(f"{V}/approvals?waiting={str(waiting).lower()}", headers=auth(o)).json()


# ---------------------------------------------------------------- currency

def test_another_currency_always_needs_the_owner(client, db, world):
    o, a = world
    allow(client, o, a, currency="USD", purposes=["data", "escrow:dataset:USD"])
    r = spend(db, a, 100, currency="EUR")
    assert r["needs_human"] and "USD, not EUR" in r["reason"]
    assert "not BTC" in spend(db, a, 100, purpose="escrow:dataset:BTC")["reason"]
    assert spend(db, a, 100, purpose="escrow:dataset:USD")["allowed"] and spend(db, a, 100, currency="usd")["allowed"]
    assert spend(db, a, 100, purpose="escrow:dataset:USD", currency="EUR") == {
        "allowed": False, "reason": "currency does not match the purpose", "needs_human": False}
    # an approved payment in another currency does not eat into this one's limits
    decide(client, o, r["approval_id"])
    assert spend(db, a, 100, currency="EUR")["allowed"]
    assert get(client, o, a)["spent_today_minor"] == 200


def test_unknown_currency_counts_in_the_limit(client, db, world):
    o, a = world
    allow(client, o, a, tx=1000, day=1000, month=1000)
    assert spend(db, a, 600)["allowed"]  # the caller does not say which currency
    assert "daily" in spend(db, a, 600, currency="USD")["reason"]


def test_allowance_input_rules(client, world):
    o, a = world
    assert allow(client, o, a, currency="dollars").status_code == 400
    assert allow(client, o, a, currency="USD", purposes=["escrow:dataset:EUR"]).status_code == 400
    assert allow(client, o, a, purposes=["x" * 65]).status_code == 400
    assert allow(client, o, a, tx=1, day=1, month=10**11).status_code == 400
    r = allow(client, o, a, tx=10**10, day=10**10, month=10**10, purposes=["b", " a ", "a"])
    assert r.status_code == 200 and r.json()["purposes"] == ["a", "b"]


def test_escrow_deal_kinds_match_escrow():
    from agora.modules.escrow import compliance
    from agora.modules.escrow.service import PURPOSES

    assert set(purposes.ESCROW_DEALS) == set(PURPOSES)
    assert set(purposes.ESCROW_CURRENCIES) == set(compliance.get_config().currencies) - {"BTC"}
    for c in purposes.options()["currencies"]:
        assert all(purposes.currency_in(p["value"]) in (None, c["currency"]) for p in c["purposes"])


# ---------------------------------------------------------------- windows and reservations

def test_owner_sees_what_is_left_and_can_give_an_amount_back(client, db, world):
    o, a = world
    allow(client, o, a, tx=1000, day=2000, month=2500)
    s = spend(db, a, 1000)["spend_id"]
    got = get(client, o, a)
    assert (got["left_today_minor"], got["left_month_minor"]) == (1000, 1500)
    assert got["day_resets_at"] <= got["month_resets_at"]
    url = f"{V}/agents/{a['id']}/spends"
    [row] = client.get(url, headers=auth(o)).json()
    assert row["counts_today"] and row["counts_this_month"] and not row["approved_by_you"]
    assert client.post(f"{url}/{s}/release", headers=auth(o)).json()["left_today_minor"] == 2000
    client.post(f"{url}/{s}/release", headers=auth(o))  # pressing twice changes nothing
    [row] = client.get(url, headers=auth(o)).json()
    assert row["released"] and row["released_at"] and not row["counts_today"]
    assert client.post(f"{url}/nope/release", headers=auth(o)).status_code == 404


def test_old_reservations_stop_counting_on_their_own(client, db, world):
    """A deal nobody closes cannot block the allowance for ever: a reservation counts only in its own day and month."""
    o, a = world
    allow(client, o, a, tx=1000, day=1000, month=1000)
    s = spend(db, a, 1000)["spend_id"]
    db.get(SpendRecord, s).created_at = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0) - timedelta(seconds=1)
    db.commit()
    assert get(client, o, a)["left_month_minor"] == 1000 and spend(db, a, 1000)["allowed"]


def test_lowering_the_limit_below_what_was_spent(client, db, world):
    o, a = world
    allow(client, o, a)
    spend(db, a, 1000)
    got = allow(client, o, a, tx=100, day=500, month=500).json()
    assert got["left_today_minor"] == got["left_month_minor"] == 0
    assert spend(db, a, 1)["needs_human"]


def test_who_cannot_spend(client, db, world, monkeypatch):
    o, a = world
    allow(client, o, a)
    from agora.modules.agents import gateway

    with monkeypatch.context() as m:
        m.setattr(gateway, "agents_paused", lambda _db: True)
        assert "paused" in spend(db, a, 1)["reason"]
    me = db.merge(o)
    for field, value in (("adult_confirmed", False), ("status", "banned"), ("status", "deactivated")):
        before = getattr(me, field)
        setattr(me, field, value)
        db.commit()
        r = spend(db, a, 1)
        assert not r["allowed"] and not r["needs_human"], field
        setattr(me, field, before)
        db.commit()
    assert spend(db, a, 1)["allowed"]
    assert not spend(db, a, 1, cp="c" * 65)["allowed"]  # never shortened to somebody else's id


def test_stopped_agent_loses_its_allowance_for_good(client, db, world):
    o, a = world
    allow(client, o, a)
    waiting = spend(db, a, 9000)["approval_id"]
    client.delete(f"/v1/byoagent/agents/{a['id']}", headers=auth(o))
    assert get(client, o, a)["enabled"] is False
    assert allow(client, o, a).status_code == 400
    assert allow(client, o, a, enabled=False).status_code == 200
    assert inbox(client, o, waiting=True) == []
    assert inbox(client, o)[0]["state"] == "agent_stopped"
    assert decide(client, o, waiting).status_code == 403


# ---------------------------------------------------------------- approvals

def test_approved_payment_goes_through_once_without_naming_the_approval(client, db, world):
    """Escrow asks again with the same payment and no approval id; before, the owner's yes led nowhere."""
    o, a = world
    r = spend(db, a, 5000, currency="USD")
    [item] = inbox(client, o, waiting=True)
    assert item["id"] == r["approval_id"] and item["state"] == "waiting" and item["amount_minor"] == 5000
    assert item["currency"] == "USD" and item["agent_name"] == "Scout"
    [told] = [n for n in client.get("/v1/notifications", headers=auth(o)).json()["items"] if n["kind"] == "agents.approval"]
    assert told["data"]["link"] == "/agent-passport?tab=approvals"  # where the owner can say yes
    assert decide(client, o, r["approval_id"]).json()["state"] == "approved"
    assert inbox(client, o, waiting=True) == []
    assert spend(db, a, 5001, currency="USD")["needs_human"] and spend(db, a, 5000, currency="EUR")["needs_human"]
    ok = spend(db, a, 5000, currency="USD")
    assert ok["allowed"] and ok["reason"] == "approved by the owner"
    again = spend(db, a, 5000, currency="USD")
    assert not again["allowed"] and again["approval_id"] != r["approval_id"]
    assert {i["id"]: i["state"] for i in inbox(client, o)}[r["approval_id"]] == "used"


def test_an_approval_that_ran_out_is_neither_reused_nor_usable(client, db, world):
    o, a = world
    first = spend(db, a, 5000)["approval_id"]
    db.get(Approval, first).expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    second = spend(db, a, 5000)["approval_id"]
    assert second != first  # before: the dead one was handed out for ever and could not be approved
    assert decide(client, o, first).status_code == 409
    assert decide(client, o, second).status_code == 200
    db.expire_all()
    db.get(Approval, second).expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    assert "expired" in spend(db, a, 5000, approval_id=second)["reason"]
    assert spend(db, a, 5000)["needs_human"]
    assert {i["state"] for i in inbox(client, o)} == {"expired", "waiting"}


def test_a_no_is_a_no_for_a_day(client, db, world):
    o, a = world
    r = spend(db, a, 5000)
    assert decide(client, o, r["approval_id"], "reject").json()["state"] == "declined"
    again = spend(db, a, 5000)
    assert not again["allowed"] and not again["needs_human"] and "said no" in again["reason"]
    assert spend(db, a, 4999)["needs_human"]  # a different payment may be asked for
    db.get(Approval, r["approval_id"]).decided_at = utcnow() - timedelta(hours=25)
    db.commit()
    assert spend(db, a, 5000)["needs_human"]


def test_take_back_a_yes(client, db, world):
    o, a = world
    r = spend(db, a, 5000)["approval_id"]
    assert decide(client, o, r, "take-back").status_code == 409
    decide(client, o, r)
    assert decide(client, o, r, "take-back").json()["state"] == "declined"
    assert not spend(db, a, 5000, approval_id=r)["allowed"] and not spend(db, a, 5000)["allowed"]
    r = spend(db, a, 6000)["approval_id"]
    decide(client, o, r)
    assert spend(db, a, 6000)["allowed"]
    assert decide(client, o, r, "take-back").status_code == 409


def test_an_agent_cannot_flood_its_owner(client, db, world):
    o, a = world
    out = [spend(db, a, 100 + i) for i in range(22)]
    assert sum(r["needs_human"] for r in out) == 20 and "too many" in out[-1]["reason"]
    assert len(client.get(f"{V}/approvals?limit=5&offset=18", headers=auth(o)).json()) == 2


def test_an_approval_of_something_else_is_not_a_spend_approval(client, db, world):
    o, a = world
    row = Approval(owner_id=o.id, agent_id=a["id"], action="post", payload={"text": "hi"}, status="pending")
    db.add(row)
    db.commit()
    assert inbox(client, o) == [] and decide(client, o, row.id).status_code == 404
    assert "not found" in spend(db, a, 1, approval_id=row.id)["reason"]


def test_people_the_owner_blocked_are_not_named(client, db, make_user, world):
    from .helpers import block

    o, a = world
    m = make_user("Milo")
    allow(client, o, a, cps=[m.id])
    spend(db, a, 100, cp=m.id)
    url = f"{V}/agents/{a['id']}/spends"
    assert client.get(url, headers=auth(o)).json()[0]["to_name"] == "Milo"
    assert get(client, o, a)["people"] == [{"user_id": m.id, "name": "Milo"}]
    block(db, m, o)
    assert "Milo" not in client.get(url, headers=auth(o)).text and "Milo" not in str(get(client, o, a))
    assert not spend(db, a, 1, cp=m.id)["allowed"]


def test_release_is_true_exactly_once(client, db, world):
    o, a = world
    allow(client, o, a)
    s = spend(db, a, 1)["spend_id"]
    assert [api.release_spend(db, s), api.release_spend(db, s), api.release_spend(db, "nope")] == [True, False, False]


def test_an_approved_escrow_deal_can_really_be_drafted(client, make_user, world):
    """Whole way through: the agent is refused, the owner says yes, the agent asks again and gets its draft, once."""
    o, a = world
    body = {"seller_id": make_user().id, "title": "t", "purpose": "dataset", "currency": "USD", "milestones": [{"amount_minor": 800}]}
    bot = auth(a["user_id"])
    r = client.post("/v1/escrow/deals", json=body, headers=bot)
    assert r.status_code == 403 and r.json()["needs_human"]
    assert decide(client, o, r.json()["approval_id"]).status_code == 200
    assert client.post("/v1/escrow/deals", json=body, headers=bot).json()["state"] == "draft"
    assert client.post("/v1/escrow/deals", json=body, headers=bot).status_code == 403
