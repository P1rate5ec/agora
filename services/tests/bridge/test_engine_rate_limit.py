"""The feed engine rate-limits per token and per account (2026-12-11 server walks): member-triggered reads must go
out on the member's own token, and an engine 429 must reach the client as 503 + Retry-After, not a bare 500."""
import httpx

from agora.modules.bridge.http import BridgeError
from agora.modules.bridge.mastodon_client import MastodonBridge
from agora.modules.bridge.token_store import InMemoryTokenStore
from tests.conftest import auth

STATUS = {"id": "10", "content": "<p>hi</p>", "created_at": "t", "account": {"id": "3"}, "visibility": "public"}


def _bridge(seen: list) -> MastodonBridge:
    def h(req):
        seen.append((req.url.path, req.headers["authorization"]))
        return httpx.Response(200, json=[STATUS] if "timelines" in req.url.path else STATUS)

    store = InMemoryTokenStore()
    store.set("7", "UTOK")
    return MastodonBridge("https://m.test", "ADMIN", store, transport=httpx.MockTransport(h))


def test_public_timeline_and_status_use_the_members_token():
    seen: list = []
    b = _bridge(seen)
    b.public_timeline(limit=5, as_account="7")
    b.get_status("10", as_account="7")
    assert seen == [("/api/v1/timelines/public", "Bearer UTOK"), ("/api/v1/statuses/10", "Bearer UTOK")]


def test_falls_back_to_the_bridge_token_without_a_member_token():
    seen: list = []
    b = _bridge(seen)
    b.public_timeline(limit=5)
    b.get_status("10", as_account="unknown")
    assert [a for _, a in seen] == ["Bearer ADMIN", "Bearer ADMIN"]


def test_engine_429_is_a_503_with_retry_after(client, make_user, monkeypatch):
    from agora.modules.feed import paging

    me = make_user()

    def busy(*a, **k):
        raise BridgeError("mastodon GET /api/v1/timelines/home", 429, "Too many requests")

    monkeypatch.setattr(paging, "home_page", busy)
    r = client.get("/v1/feed/home", headers=auth(me))
    assert r.status_code == 503
    assert r.headers["retry-after"] == "30"
    assert "mastodon" not in r.text.lower() and "timelines" not in r.text


def test_other_engine_failures_are_a_generic_502(client, make_user, monkeypatch):
    from agora.modules.feed import paging

    me = make_user()

    def broken(*a, **k):
        raise BridgeError("mastodon GET /api/v1/timelines/home", 500, "boom")

    monkeypatch.setattr(paging, "home_page", broken)
    r = client.get("/v1/feed/home", headers=auth(me))
    assert r.status_code == 502
    assert "mastodon" not in r.text.lower() and "boom" not in r.text
