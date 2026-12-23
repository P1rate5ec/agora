""""Sign out everywhere" against the engines, unmodified (MockTransport; not a live engine).

Chat: there is no admin call to end another account's sessions, so the bridge rotates the member's own API key
(the thing every Agora client and any thief holds). Feed: Agora owns the OAuth client every feed token was minted
for, so the stored token is revoked and forgotten.
"""
from __future__ import annotations

import base64

import httpx
import pytest

from agora.modules.bridge.http import BridgeError
from agora.modules.bridge.mastodon_client import MastodonBridge
from agora.modules.bridge.token_store import InMemoryTokenStore
from agora.modules.bridge.zulip_client import ZulipBridge

KEY = "k" * 40


def _chat(seen, *, regenerate=200):
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.method == "GET" and req.url.path == "/api/v1/users/7":
            return httpx.Response(200, json={"result": "success", "user": {
                "user_id": 7, "email": "user7@chat.test", "delivery_email": "user7@chat.test", "is_active": True}})
        if req.method == "POST" and req.url.path == "/api/v1/jwt/fetch_api_key":
            return httpx.Response(200, json={"result": "success", "api_key": "MEMBERKEY",
                                             "email": "user7@chat.test", "user": {"user_id": 7}})
        if req.method == "POST" and req.url.path == "/api/v1/users/me/api_key/regenerate":
            if regenerate >= 400:
                return httpx.Response(regenerate, json={"result": "error", "msg": "no"})
            return httpx.Response(200, json={"result": "success", "api_key": "NEWKEY"})
        return httpx.Response(404, json={"result": "error", "msg": "no"})
    return handler


def _bridge(handler):
    return ZulipBridge("https://chat.test", "bot@chat.test", "BOTKEY", transport=httpx.MockTransport(handler),
                       admin_auth=("admin@chat.test", "ADMINKEY"))


def test_chat_signout_rotates_the_members_own_key_as_that_member(monkeypatch):
    monkeypatch.setenv("AGORA_CHAT_JWT_KEY", KEY)
    seen: list[httpx.Request] = []
    bridge = _bridge(_chat(seen))
    assert bridge.member_signout_supported() is True
    assert bridge.end_user_sessions("7") == {"rotated": True}
    rotate = seen[-1]
    assert rotate.url.path == "/api/v1/users/me/api_key/regenerate"
    user, key = base64.b64decode(rotate.headers["authorization"].split()[1]).decode().split(":")
    assert (user, key) == ("user7@chat.test", "MEMBERKEY")  # as the member, with the key the fetch answered


def test_chat_signout_without_the_shared_key_is_reported_not_configured(monkeypatch):
    monkeypatch.delenv("AGORA_CHAT_JWT_KEY", raising=False)
    bridge = _bridge(_chat([]))
    assert bridge.member_signout_supported() is False
    with pytest.raises(BridgeError) as exc:
        bridge.end_user_sessions("7")
    assert exc.value.status == 503


def test_chat_signout_raises_when_the_engine_refuses_the_rotation(monkeypatch):
    monkeypatch.setenv("AGORA_CHAT_JWT_KEY", KEY)
    with pytest.raises(BridgeError):
        _bridge(_chat([], regenerate=500)).end_user_sessions("7")


def _feed(seen, *, status=200):
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.method == "POST" and req.url.path == "/oauth/revoke":
            return httpx.Response(status, json={})
        return httpx.Response(404, json={"error": "no"})
    return handler


def _feed_bridge(handler, store):
    return MastodonBridge("https://f.test", "ADMIN", store, transport=httpx.MockTransport(handler),
                          oauth_client_id="cid", oauth_client_secret="csecret")


def test_feed_signout_revokes_and_forgets_the_token_agora_holds():
    store = InMemoryTokenStore()
    store.set("42", "MEMBERTOKEN")
    seen: list[httpx.Request] = []
    out = _feed_bridge(_feed(seen), store).revoke_user_tokens("42")
    assert out == {"revoked": True, "forgotten": True}
    form = dict(x.split("=", 1) for x in seen[-1].content.decode().split("&"))
    assert form == {"token": "MEMBERTOKEN", "client_id": "cid", "client_secret": "csecret"}
    assert store.get("42") is None


def test_feed_signout_is_idempotent_and_tolerates_an_unknown_token():
    store = InMemoryTokenStore()
    bridge = _feed_bridge(_feed([], status=401), store)
    assert bridge.revoke_user_tokens("42") == {"revoked": False, "forgotten": False}  # nothing stored
    store.set("42", "T")
    assert bridge.revoke_user_tokens("42") == {"revoked": True, "forgotten": True}  # engine says 401: still gone
    assert bridge.revoke_user_tokens("42") == {"revoked": False, "forgotten": False}


def test_feed_signout_raises_when_the_engine_is_down():
    store = InMemoryTokenStore()
    store.set("42", "T")
    with pytest.raises(BridgeError):
        _feed_bridge(_feed([], status=500), store).revoke_user_tokens("42")
    assert store.get("42") == "T"  # nothing forgotten: the outbox retries
