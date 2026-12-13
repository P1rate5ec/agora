"""Who shares a rate-limit budget: IPv6 callers per /64, the agent OAuth token route per (client, IP), owned AI agents
with their owner; and a fail-closed limiter probes Redis at most once per second while its circuit is open."""
from __future__ import annotations

import base64
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from agora.core import http as core_http
from agora.core.config import get_settings
from agora.core.ratelimit import AnonRateLimiter, RedisRateLimiter, ip_bucket, oauth_client_key
from tests.conftest import auth
from tests.core.test_rate_limit_shared import FakeRedis

TOKEN = "/v1/byoagent/oauth/token"


@pytest.fixture
def app_with(monkeypatch):
    made = []

    def make(**env: str):
        from agora.main import create_app

        for k, v in env.items():
            monkeypatch.setenv(k, v)
        get_settings.cache_clear()
        app = create_app()
        made.append(app)
        return app

    yield make
    get_settings.cache_clear()


def _post_from(app, host: str, path: str, **kw) -> int:
    import asyncio

    async def go() -> int:
        transport = httpx.ASGITransport(app=app, client=(host, 1234))
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return (await c.post(path, **kw)).status_code

    return asyncio.run(go())


def test_ip_bucket_groups_ipv6_by_64():
    assert ip_bucket("2001:db8:1:2:aaaa::1") == ip_bucket("2001:db8:1:2:ffff:ffff:ffff:ffff") == "2001:db8:1:2::/64"
    assert ip_bucket("2001:db8:1:3::1") != ip_bucket("2001:db8:1:2::1")
    assert ip_bucket("::ffff:192.0.2.7") == ip_bucket("192.0.2.7") == "192.0.2.7"
    assert ip_bucket("198.51.100.1") != ip_bucket("198.51.100.2")
    assert ip_bucket("testclient") == "testclient" and ip_bucket("unknown") == "unknown"


def test_ipv6_addresses_in_one_64_share_the_auth_budget(app_with):
    app = app_with(AGORA_RATE_CLASS_AUTH_PER_MINUTE="2")
    body = {"json": {"email": "a@example.org"}}
    codes = [_post_from(app, f"2001:db8:5:6::{i}", "/v1/waitlist/join", **body) for i in (1, 2, 3)]
    assert codes[2] == 429 and 429 not in codes[:2]
    assert _post_from(app, "2001:db8:5:7::1", "/v1/waitlist/join", **body) != 429  # another /64


def test_oauth_client_key_reads_form_json_and_basic():
    a = oauth_client_key(b"grant_type=refresh_token&client_id=app-one", "application/x-www-form-urlencoded", None)
    b = oauth_client_key(b'{"client_id": "app-one"}', "application/json", None)
    basic = "Basic " + base64.b64encode(b"app-one:").decode()
    c = oauth_client_key(b"grant_type=refresh_token", "application/x-www-form-urlencoded", basic)
    assert a == b == c and a != "-" and "app-one" not in a
    assert oauth_client_key(b"grant_type=x", "", None) == "-"
    assert oauth_client_key(b"client_id=app-two", "", None) != a


def test_token_route_budget_is_per_client_behind_one_egress(app_with):
    app = app_with(AGORA_RATE_CLASS_AUTH_PER_MINUTE="2", AGORA_ANON_RATE_LIMIT_PER_MINUTE="1000")
    egress = "203.0.113.9"

    def tok(cid: str) -> int:
        return _post_from(app, egress, TOKEN, data={"grant_type": "refresh_token", "refresh_token": "x", "client_id": cid})

    noisy = [tok("noisy-app") for _ in range(4)]
    assert noisy[2:] == [429, 429]
    assert tok("quiet-app") != 429  # another AI app behind the same egress keeps its own budget
    assert _post_from(app, "203.0.113.10", TOKEN, data={"grant_type": "refresh_token", "client_id": "noisy-app"}) != 429


def test_the_token_route_still_reads_its_form_after_the_middleware(app_with):
    app = app_with()
    r = TestClient(app).post(TOKEN, data={"grant_type": "nope", "client_id": "x"})
    assert r.status_code == 400 and r.json()["error"] == "unsupported_grant_type"  # the body reached the route


def test_owned_agents_share_their_owners_class_budget(app_with, make_user):
    owner = make_user("Owner")
    bots = [make_user(f"Bot {i}", is_agent=True, owner_user_id=owner.id) for i in range(3)]
    other = make_user("Other")
    app = app_with(AGORA_RATE_CLASS_SEARCH_PER_MINUTE="2")
    with TestClient(app) as c:
        codes = [c.get("/v1/search?q=ab", headers=auth(u)).status_code for u in bots]
        assert 429 not in codes[:2] and codes[2] == 429  # every agent call counts for the owner
        assert c.get("/v1/search?q=ab", headers=auth(owner)).status_code == 429
        assert c.get("/v1/search?q=ab", headers=auth(other)).status_code == 200


def test_fail_closed_limiter_probes_redis_once_per_second():
    r = FakeRedis()
    lim = RedisRateLimiter(r, "class_search", 100, AnonRateLimiter(100), fail_closed=True)
    r.down = True
    assert not lim.allow("k") and lim.circuit_open()
    calls = r.calls
    for _ in range(50):
        assert not lim.allow("k") and lim.blocked("k")
    assert r.calls == calls  # no probe inside the first second
    lim._next_probe = time.monotonic() - 0.01  # a second has passed: one probe, still down
    assert not lim.allow("k") and not lim.allow("k")
    assert r.calls == calls + 1
    r.down = False
    lim._next_probe = time.monotonic() - 0.01  # another second: the probe finds Redis back and closes the circuit
    assert lim.allow("k") and not lim.circuit_open()
    assert lim.allow("k") and r.calls == calls + 3


def test_fail_open_limiter_does_not_probe():
    r = FakeRedis()
    lim = RedisRateLimiter(r, "ip", 100, AnonRateLimiter(100))
    r.down = True
    assert lim.allow("k")
    calls = r.calls
    lim._next_probe = 0.0
    assert lim.allow("k") and r.calls == calls  # in-process fallback until OPEN_SECONDS pass


def test_core_http_reexports_the_key_helpers():
    assert core_http.ip_bucket is ip_bucket and core_http.oauth_client_key is oauth_client_key


def test_route_variants_do_not_reach_search_outside_its_class(client, make_user):
    from agora.core.costclasses import classify

    u = make_user("Ann")
    assert client.head("/v1/search?q=x", headers=auth(u)).status_code == 405  # not served, so no class needed
    assert client.get("/v1/Search?q=x", headers=auth(u)).status_code == 404
    assert classify("GET", "/v1/matching/suggestions/") == classify("GET", "/v1/search") == "search"


def test_rotating_client_ids_stay_under_the_per_ip_token_ceiling(app_with):
    app = app_with(AGORA_RATE_CLASS_AUTH_PER_MINUTE="2", AGORA_ANON_RATE_LIMIT_PER_MINUTE="2",
                   AGORA_FEATURE_BYOAGENT="ga")
    codes = [_post_from(app, "203.0.113.50", TOKEN,
                        data={"grant_type": "refresh_token", "refresh_token": f"guess{i}", "client_id": f"fake-{i}"})
             for i in range(30)]
    assert 429 not in codes[:8] and set(codes[8:]) == {429}  # ceiling: 4 x the auth budget, all client_ids together
    assert _post_from(app, "203.0.113.51", TOKEN, data={"grant_type": "refresh_token", "client_id": "fake-0"}) != 429


def test_the_token_ceiling_is_configurable(app_with):
    app = app_with(AGORA_RATE_CLASS_AUTH_PER_MINUTE="2", AGORA_OAUTH_TOKEN_IP_PER_MINUTE="3")
    codes = [_post_from(app, "203.0.113.52", TOKEN, data={"grant_type": "refresh_token", "client_id": f"c{i}"})
             for i in range(5)]
    assert 429 not in codes[:3] and codes[3:] == [429, 429]
