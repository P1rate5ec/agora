"""The overall AI limit: one ceiling over every member, group and system call, and who hears about it."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from agora.core import llm
from agora.modules.agents import gateway, spendcap, usage
from agora.modules.agents import runtime as rt
from agora.modules.agents.models import BudgetCounter, Usage
from agora.modules.notifications.models import NotificationItem
from tests.conftest import auth

MSG = [{"role": "user", "content": "hello"}]


class Hosted:
    """A stand-in for a hosted model that bills `out` answer tokens on the standard tier (US$10 per million)."""

    def __init__(self, out: int = 10_000, model: str = "claude-sonnet-5-6"):
        self.out, self.model, self.calls = out, model, 0

    def complete(self, system, messages, max_tokens=1024, tier="standard"):
        self.calls += 1
        return llm.LLMResult("ok", 0, self.out, self.model)


def _ask(db, **who):
    who = who or {"owner_id": "u1"}
    return gateway.complete(db, purpose="test.cap", system="S", messages=MSG, count_rate=False, **who)


def _spent(db, usd, **who):
    db.add(Usage(purpose="old", model="x", cost_usd=usd, **who))
    db.commit()


def _alerts(db, user):
    return list(db.scalars(select(NotificationItem).where(NotificationItem.user_id == user.id, NotificationItem.kind == spendcap.KIND)
                           .order_by(NotificationItem.created_at)))


def test_low_default_and_environment(monkeypatch, db):
    monkeypatch.delenv("AGORA_AI_DAILY_USD", raising=False)
    monkeypatch.delenv("AGORA_AI_MONTHLY_USD", raising=False)
    assert (spendcap.defaults()["daily_usd"], spendcap.defaults()["monthly_usd"]) == (2.0, 20.0)
    monkeypatch.setenv("AGORA_AI_DAILY_USD", "5")
    monkeypatch.setenv("AGORA_AI_MONTHLY_USD", "0")
    assert (rt.budget_for(db, *spendcap.SCOPE)["daily_usd"], rt.budget_for(db, *spendcap.SCOPE)["monthly_usd"]) == (5.0, 0.0)
    for bad in ("nan", "inf", "-1", "lots"):  # a typing mistake never removes the limit
        monkeypatch.setenv("AGORA_AI_DAILY_USD", bad)
        assert spendcap.defaults()["daily_usd"] == 2.0


def test_many_members_groups_and_jobs_share_one_limit(db):
    model = Hosted(out=40_000)  # US$0.40 a call
    llm.set_llm(model)
    done = 0
    with pytest.raises(rt.BudgetExceeded) as e:
        for i in range(20):
            _ask(db, **[{"owner_id": f"u{i}"}, {"group_id": f"g{i}"}, {"owner_id": None}][i % 3])
            done += 1
    assert done == model.calls <= 5  # US$2 a day, although nobody used up an allowance of their own
    assert e.value.scope == "global" and e.value.detail == "Agora has used all of its AI for today. It starts again at midnight UTC."
    assert rt.usage_totals(db, *spendcap.SCOPE)["day"]["usd"] <= 2.0
    seen = usage.plain(db, "owner", "u0")
    assert seen["exhausted"] is False or "Agora has used" in seen["text"]


def test_a_refused_call_leaves_no_reservation_anywhere(db, fake_llm):
    rt.set_budget(db, *spendcap.SCOPE, daily_usd=0)
    db.commit()
    llm.set_llm(Hosted())
    with pytest.raises(rt.BudgetExceeded):
        _ask(db)
    assert {(c.tokens, c.usd) for c in db.scalars(select(BudgetCounter))} == {(0, 0.0)}


def test_what_was_spent_before_counts(db):
    _spent(db, 19.99, owner_id="someone")
    llm.set_llm(Hosted())
    with pytest.raises(rt.BudgetExceeded) as e:
        rt.set_budget(db, *spendcap.SCOPE, daily_usd=100)
        db.commit()
        _ask(db)
    assert e.value.period == "monthly" and "this month" in e.value.detail


def test_admins_are_told_once_at_80_and_once_when_it_stops(db, make_user):
    admin, member = make_user("Root", is_admin=True), make_user("Ann")
    llm.set_llm(Hosted(out=30_000))  # US$0.30
    _spent(db, 1.0, owner_id="someone")
    _ask(db)
    assert _alerts(db, admin) == []
    _ask(db, owner_id="u2")  # 1.60 of 2.00
    first = _alerts(db, admin)
    assert [a.title for a in first] == ["80% of Agora's AI limit for today is used"] and first[0].data["percent"] == 80
    llm.set_llm(Hosted(out=100))
    _ask(db, owner_id="u3")
    assert len(_alerts(db, admin)) == 1
    llm.set_llm(Hosted(out=30_000))
    for _ in range(3):
        with pytest.raises(rt.BudgetExceeded):
            for i in range(9):
                _ask(db, owner_id=f"x{i}")
    assert [a.title for a in _alerts(db, admin)][1:] == ["Agora's AI limit for today is reached"]
    assert _alerts(db, member) == []
    rt.set_budget(db, *spendcap.SCOPE, daily_usd=2.3)  # a new limit warns anew
    db.commit()
    _ask(db, owner_id="again")
    assert len(_alerts(db, admin)) == 3


def test_a_limit_of_zero_stops_ai_without_alarms(db, make_user):
    admin = make_user("Root", is_admin=True)
    rt.set_budget(db, *spendcap.SCOPE, daily_usd=0)
    db.commit()
    llm.set_llm(Hosted())
    with pytest.raises(rt.BudgetExceeded):
        _ask(db)
    assert _alerts(db, admin) == []


def test_a_broken_warning_never_loses_the_answer(db, monkeypatch):
    monkeypatch.setattr(spendcap, "_watch", lambda *a: 1 / 0)
    llm.set_llm(Hosted())
    assert _ask(db) == "ok"


def test_admin_route(client, make_user):
    admin, member = make_user("Root", is_admin=True), make_user("Ann")
    url = "/v1/agents/budgets/global/all"
    assert client.get(url, headers=auth(member)).status_code == 403 == client.put(url, json={"daily_usd": 9}, headers=auth(member)).status_code
    h = auth(admin, roles="admin")
    got = client.get(url, headers=h).json()
    assert got["budget"]["monthly_usd"] == 20.0 and got["used"]["day"]["usd"] == 0
    assert client.put(url, json={"monthly_usd": 35.5}, headers=h).json()["monthly_usd"] == 35.5
    assert client.get("/v1/agents/budgets/global/other", headers=h).status_code == 404
    for bad in ('{"daily_usd": Infinity}', '{"daily_usd": NaN}', '{"daily_usd": -1}', '{"daily_tokens": 9999999999999}'):
        r = client.put(url, content=bad, headers={**h, "content-type": "application/json"})
        assert r.status_code == 422, bad


def test_member_sees_that_agora_is_out_of_ai(client, db, make_user):
    u = make_user("Ann")
    _spent(db, 2.5, owner_id="someone")
    seen = client.get("/v1/agents/overview", headers=auth(u)).json()["usage"]
    assert seen["exhausted"] and seen["text"].startswith("Agora has used all of its AI for today") and seen["today_percent"] == 0
