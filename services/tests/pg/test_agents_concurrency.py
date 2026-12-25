"""AI rate limit and background work on Postgres: real threads, separate sessions."""
from __future__ import annotations

import os
import time

import pytest
from sqlalchemy import select

from agora.core import groups, llm
from agora.core.db import session_factory
from agora.core.models import User
from agora.modules.agents import gateway, personal, spendcap
from agora.modules.agents import runtime as rt
from agora.modules.agents.models import BudgetCounter, RateHit
from tests.conftest import auth
from tests.pg.test_core_concurrency import _run

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")


class _Slow(llm.FakeLLM):
    def complete(self, system, messages, max_tokens=1024, tier="standard"):
        time.sleep(0.2)
        return super().complete(system, messages, max_tokens, tier)


def test_simultaneous_requests_cannot_pass_the_rate_limit_together():
    llm.set_llm(_Slow())
    msg = [{"role": "user", "content": "x"}]
    out = _run(rt.RATE_LIMIT_PER_MINUTE + 6, lambda db, i: gateway.complete(db, purpose="race", system="S", messages=msg, owner_id="u-rate"))
    assert sum(isinstance(o, str) for o in out) == rt.RATE_LIMIT_PER_MINUTE, out
    assert sum(isinstance(o, rt.RateLimited) for o in out) == 6
    with session_factory()() as s:
        assert s.query(RateHit).filter_by(key="owner:u-rate").count() == rt.RATE_LIMIT_PER_MINUTE


def test_a_prescreen_runs_after_the_answer_on_the_pool(client, db, make_user):
    llm.set_llm(_Slow())
    a, b = make_user("Ann"), make_user("Bob")
    groups.create_group(db, "G", a.id, [b.id])
    for u in (a, b):
        rt.get_settings_row(db, u.id).ai_opt_in = True
        personal.create_personal(db, u.id)
    db.commit()
    assert db.get(User, a.id) is not None
    db.commit()
    r = client.post("/v1/agents/prescreen", json={"other_user_id": b.id}, headers=auth(a)).json()
    assert r["status"] == "running"
    for _ in range(60):
        got = client.get(f"/v1/agents/prescreen/{r['id']}", headers=auth(a)).json()
        if got["status"] != "running":
            break
        time.sleep(0.25)
    assert got["status"] == "done", got
    assert len(got["turns"]) == 4


def test_many_members_at_once_cannot_pass_the_overall_limit(monkeypatch):
    """24 members, each inside their own allowance, share US$1: reserved in the database before the call, no deadlock."""
    monkeypatch.setenv("AGORA_LLM_STANDARD_RETENTION_OK", "1")  # the imitation counts as a hosted provider

    class Hosted:
        calls = 0

        def complete(self, system, messages, max_tokens=1024, tier="standard"):
            Hosted.calls += 1
            time.sleep(0.1)
            return llm.LLMResult("ok", 0, 10_000, "claude-sonnet-5-6")  # US$0.10

    llm.set_llm(Hosted())
    with session_factory()() as s:
        rt.set_budget(s, *spendcap.SCOPE, daily_usd=1.0)
        s.commit()
    msg = [{"role": "user", "content": "x"}]
    out = _run(24, lambda db, i: gateway.complete(db, purpose="race", system="S", messages=msg, owner_id=f"u-cap{i}", max_tokens=6_000))
    good = sum(o == "ok" for o in out)
    refused = [o for o in out if isinstance(o, rt.BudgetExceeded)]
    assert 0 < good == Hosted.calls <= 10 and good + len(refused) == 24, out
    assert {o.scope for o in refused} == {"global"}
    with session_factory()() as s:
        assert abs(rt.usage_totals(s, *spendcap.SCOPE)["day"]["usd"] - good * 0.1) < 1e-6
        day = s.scalar(select(BudgetCounter).where(BudgetCounter.scope_type == "global", BudgetCounter.period.like("d:%")))
        assert abs(day.usd - good * 0.1) < 1e-6  # settled to what was really used
