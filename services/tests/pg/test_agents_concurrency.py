"""AI rate limit and background work on Postgres: real threads, separate sessions."""
from __future__ import annotations

import os
import time

import pytest

from agora.core import groups, llm
from agora.core.db import session_factory
from agora.core.models import User
from agora.modules.agents import gateway, personal
from agora.modules.agents import runtime as rt
from agora.modules.agents.models import RateHit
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
