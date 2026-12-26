"""Kimi H7: rate limits are shared across API processes (one store), survive a restart, have cost classes, and fail
closed for expensive classes when the shared store is unreachable (cheap classes fall back to in-process counts)."""
from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from agora.core import costclasses
from agora.core import http as core_http
from agora.core.config import get_settings
from agora.core.ratelimit import (
    AnonRateLimiter,
    RedisRateLimiter,
    build_rate_limits,
    hashed_key,
    shared_limiter,
)
from tests.conftest import auth


class FakeRedis:
    """A minimal Redis for one host: MULTI/EXEC pipelines of INCR/EXPIRE, GET. `down` makes every call fail."""

    def __init__(self) -> None:
        self.store: dict[str, int] = {}
        self.down = False
        self.calls = 0

    def _check(self) -> None:
        self.calls += 1
        if self.down:
            raise ConnectionError("redis down")

    def pipeline(self):
        outer, ops = self, []

        class P:
            def incr(self, k):
                ops.append(("incr", k))

            def expire(self, k, s):
                ops.append(("expire", k))

            def execute(self):
                outer._check()
                out = []
                for op, k in ops:
                    if op == "incr":
                        outer.store[k] = outer.store.get(k, 0) + 1
                        out.append(outer.store[k])
                    else:
                        out.append(True)
                return out
        return P()

    def get(self, k):
        self._check()
        return self.store.get(k)


def test_two_processes_share_counts_and_a_restart_keeps_them():
    r = FakeRedis()
    a = build_rate_limits(get_settings(), r)  # API process 1
    b = build_rate_limits(get_settings(), r)  # API process 2, same Redis
    a.user.per_minute = b.user.per_minute = 3
    assert a.user.allow("u:m1", 0) and b.user.allow("u:m1", 1) and a.user.allow("u:m1", 2)
    assert not b.user.allow("u:m1", 3)  # the second process sees the first one's counts
    restarted = build_rate_limits(get_settings(), r)
    restarted.user.per_minute = 3
    assert not restarted.user.allow("u:m1", 4)  # counts live in Redis, not in the process
    assert restarted.user.allow("u:m1", 61)  # next fixed window


def test_redis_keys_hold_no_raw_identifiers():
    r = FakeRedis()
    lim = RedisRateLimiter(r, "anon", 5, AnonRateLimiter(5))
    lim.allow("anon:203.0.113.9")
    lim.allow("u:member-42")
    assert all("203.0.113.9" not in k and "member-42" not in k for k in r.store)
    assert any(hashed_key("u:member-42") in k for k in r.store)


def test_cost_classes_classify_routes():
    c = costclasses.classify
    assert c("GET", "/v1/search") == "search" and c("GET", "/v1/matching/suggestions") == "search"
    assert c("POST", "/v1/waitlist/join") == "auth" and c("POST", "/v1/groups/links/tok/accept") == "auth"
    assert c("POST", "/v1/integrations/orcid/sync") == "external"
    assert c("GET", "/v1/integrations/identity/search") == "external"
    assert c("POST", "/v1/agents/groups/g1/ask") == "ai" and c("POST", "/v1/frontdesk/public/x/ask") == "ai"
    assert c("POST", "/v1/feed/media") == "upload" and c("POST", "/v1/avatars/me/photo") == "upload"
    assert c("POST", "/v1/requests") == "messaging" and c("POST", "/v1/feed/posts/s1/replies") == "messaging"
    assert c("GET", "/v1/groups") is None and c("GET", "/v1/feed/home") is None and c("DELETE", "/v1/search") is None
    budgets = costclasses.class_budgets()
    assert set(budgets) == {"auth", "external", "search", "ai", "upload", "messaging"}
    assert all(closed for _, closed in budgets.values()) and not costclasses.fails_closed("read")


@pytest.mark.parametrize("path", [
    "coldread/submissions/s/ai-reader", "coldread/submissions/s/compare", "frontdesk/desks/d/preview",
    "frontdesk/desks/d/questions/q/draft", "handover/interviews/i/answer", "handover/interviews/i/draft", "paperrooms",
    "paperrooms/translate", "paperrooms/r/regenerate", "tally/inbox/d/draft", "signedskills/versions/v/test",
    "referee/sessions/s/approve", "houseexam/exams/e/runner-results", "houseexam/exams/e/runs/r/retry",
])
def test_every_route_that_asks_the_ai_has_the_ai_budget(path):
    """Features built on separate branches: each of these starts a model call."""
    assert costclasses.classify("POST", f"/v1/{path}") == "ai"
    assert costclasses.classify("PUT", "/v1/handover/interviews/i/draft") is None  # saving one's own text
    assert costclasses.classify("POST", "/v1/paperrooms/r/join") is None


def test_class_budget_env_override(monkeypatch):
    monkeypatch.setenv("AGORA_RATE_CLASS_SEARCH_PER_MINUTE", "7")
    monkeypatch.setenv("AGORA_RATE_CLASS_AI_PER_MINUTE", "0")
    lim = build_rate_limits(get_settings())
    assert lim.classes["search"].per_minute == 7
    assert lim.classes["ai"].allow("u:x") and lim.classes["ai"].allow("u:x")  # 0 = off


def test_fail_closed_vs_fail_open_when_the_store_errors(caplog):
    r = FakeRedis()
    limits = build_rate_limits(get_settings(), r)
    r.down = True
    with caplog.at_level(logging.WARNING, logger="agora.http"):
        for _ in range(3):
            assert limits.user.allow("u:m1")  # cheap: in-process fallback answers
            assert not limits.classes["search"].allow("u:m1")  # expensive: denied while Redis is down
            assert limits.classes["search"].blocked("u:m1")
    warnings = [rec.getMessage() for rec in caplog.records if rec.levelno == logging.WARNING]
    assert sum("class_search" in m for m in warnings) == 1 and sum(" user:" in m for m in warnings) == 1  # once each
    assert all("m1" not in m for m in warnings)  # no caller key in the log
    # Redis back: once the circuit closes the class answers from Redis again
    r.down = False
    limits.classes["search"]._open_until = 0.0
    assert limits.classes["search"].allow("u:m1")


def test_shared_limiter_is_one_api_for_modules():
    r = FakeRedis()
    state = type("S", (), {})()
    state.rate_limits = build_rate_limits(get_settings(), r)
    local = AnonRateLimiter(2)
    lim = shared_limiter(state, "mod_scope", 2, "external", local)
    assert isinstance(lim, RedisRateLimiter) and lim.fail_closed and lim.client is r
    assert shared_limiter(state, "mod_scope", 2, "external", local) is lim  # cached per app and scope
    other = type("S", (), {})()
    other.rate_limits = build_rate_limits(get_settings(), r)  # another process
    assert lim.allow("k") and shared_limiter(other, "mod_scope", 2, "external").allow("k") and not lim.allow("k")
    assert not shared_limiter(state, "cheap", 1, "read").fail_closed
    no_redis = type("S", (), {})()
    no_redis.rate_limits = build_rate_limits(get_settings())  # no Redis configured: in process
    assert shared_limiter(no_redis, "mod_scope", 2, "external", local) is local


def _app(monkeypatch, redis_client, **env: str):
    from agora.main import create_app

    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    real = core_http.build_rate_limits
    monkeypatch.setattr(core_http, "build_rate_limits", lambda s, redis_client=redis_client: real(s, redis_client))
    return create_app()


def test_class_budget_is_shared_by_two_api_processes_over_http(monkeypatch, make_user):
    r = FakeRedis()
    u = make_user("Searcher")
    one = _app(monkeypatch, r, AGORA_RATE_CLASS_SEARCH_PER_MINUTE="2")
    two = _app(monkeypatch, r, AGORA_RATE_CLASS_SEARCH_PER_MINUTE="2")
    with TestClient(one) as c1, TestClient(two) as c2:
        assert c1.get("/v1/search?q=ab", headers=auth(u)).status_code == 200
        assert c2.get("/v1/search?q=ab", headers=auth(u)).status_code == 200
        assert c1.get("/v1/search?q=ab", headers=auth(u)).status_code == 429  # third search in the minute, any process
        assert c2.get("/v1/groups", headers=auth(u)).status_code == 200  # a cheap read has no class budget


def test_redis_outage_denies_expensive_routes_but_serves_cheap_ones(monkeypatch, make_user):
    r = FakeRedis()
    u = make_user("Reader")
    app = _app(monkeypatch, r)
    with TestClient(app) as c:
        r.down = True
        assert c.get("/v1/groups", headers=auth(u)).status_code == 200  # ip/user limits fall back in process
        assert c.get("/v1/search?q=ab", headers=auth(u)).status_code == 429  # search class fails closed
        assert c.post("/v1/waitlist/join", json={"email": "a@example.org"}).status_code == 429  # auth class, per IP
