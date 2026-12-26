"""The rate limit counts admitted requests (also running ones); one member cannot use up a whole group's day."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core import llm
from agora.modules.agents import api as agents_api
from agora.modules.agents import ratelimit
from agora.modules.agents import runtime as rt
from agora.modules.agents.models import RateHit
from tests.agents.world import FailingLLM, agents_of, group
from tests.conftest import auth

MSG = [{"role": "user", "content": "x"}]


def test_running_requests_count(db, fake_llm):
    """Every call starts the next one before it returns: all of them are in flight at once."""
    refused = []

    def nested(_system, _messages):
        try:
            agents_api.ask_llm(db, "u1", "t", "S", MSG)
        except rt.RateLimited as exc:
            refused.append(exc)
        return "ok"

    fake_llm.responder = nested
    agents_api.ask_llm(db, "u1", "t", "S", MSG)
    assert len(fake_llm.calls) == rt.RATE_LIMIT_PER_MINUTE and len(refused) == 1


def test_failed_calls_count_and_the_window_slides(db):
    llm.set_llm(FailingLLM(TimeoutError()))
    for _ in range(rt.RATE_LIMIT_PER_MINUTE):
        with pytest.raises(agents_api.rt.HTTPException) as e:
            agents_api.ask_llm(db, "u1", "t", "S", MSG)
        assert e.value.status_code == 503
    with pytest.raises(rt.RateLimited):
        agents_api.ask_llm(db, "u1", "t", "S", MSG)
    assert db.query(RateHit).count() == rt.RATE_LIMIT_PER_MINUTE  # a refused request is not recorded
    for h in db.query(RateHit):
        h.created_at = h.created_at - timedelta(minutes=2)
    db.commit()
    ratelimit.take(db, "owner:u1")


def test_a_job_takes_one_slot_and_only_from_who_asked(client, db, make_user):
    a, b = make_user("Ann"), make_user("Bob")
    group(db, a, b)
    ag_a, ag_b = agents_of(db, a, b)
    assert client.post("/v1/agents/prescreen", json={"other_user_id": b.id}, headers=auth(a)).json()["status"] == "done"
    keys = [h.key for h in db.query(RateHit)]
    assert keys == [f"agent:{ag_a.id}"] and ag_b.id not in str(keys)


def test_one_member_cannot_drain_the_group(client, db, make_user, monkeypatch):
    a, b = make_user("Ann"), make_user("Bob")
    g = group(db, a, b, with_assistant=True)
    monkeypatch.setitem(rt.DEFAULT_BUDGETS, "asker", {"daily_tokens": 2000, "monthly_tokens": 2000, "daily_usd": 1.0, "monthly_usd": 1.0})
    seen = [client.post(f"/v1/agents/groups/{g.id}/ask", json={"text": "q " * 600}, headers=auth(a)) for _ in range(3)]
    assert seen[0].status_code == 200 and seen[-1].status_code == 429
    assert "your share of this group's AI allowance for today" in seen[-1].json()["detail"]
    assert client.post(f"/v1/agents/groups/{g.id}/ask", json={"text": "short"}, headers=auth(b)).status_code == 200


def test_usage_in_plain_numbers(client, db, make_user, fake_llm):
    a = make_user("Ann")
    out = client.get("/v1/agents/usage", headers=auth(a)).json()["plain"]
    assert out["today_percent"] == 0 and "not used AI today" in out["text"] and not out["exhausted"]
    agents_api.ask_llm(db, a.id, "t", "S", [{"role": "user", "content": "x" * 4000}])
    db.commit()
    out = client.get("/v1/agents/usage", headers=auth(a)).json()["plain"]
    assert out["today_requests"] == 1 and out["today_percent"] >= 1 and "1 request)" in out["text"]
    rt.set_budget(db, "owner", a.id, daily_tokens=10)
    db.commit()
    out = client.get("/v1/agents/usage", headers=auth(a)).json()["plain"]
    assert out["exhausted"] and "midnight UTC" in out["text"]
