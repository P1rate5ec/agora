"""ZulipBridge.member_api_key: the engine's JWT key fetch for one member's own chat key."""
from __future__ import annotations

import httpx
import jwt
import pytest

from agora.modules.bridge.http import BridgeError
from agora.modules.bridge.zulip_client import ZulipBridge

KEY = "k" * 40


def _bridge(handler):
    return ZulipBridge("https://chat.test", "bot@chat.test", "BOTKEY", transport=httpx.MockTransport(handler),
                       admin_auth=("admin@chat.test", "ADMINKEY"))


def _engine(seen, *, answered_id=7, active=True):
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.method == "GET" and req.url.path == "/api/v1/users/7":
            return httpx.Response(200, json={"result": "success", "user": {
                "user_id": 7, "email": "user7@chat.test", "delivery_email": "ann+agora@example.org", "is_active": active}})
        if req.method == "POST" and req.url.path == "/api/v1/jwt/fetch_api_key":
            return httpx.Response(200, json={"result": "success", "api_key": "MEMBERKEY", "email": "user7@chat.test",
                                             "user": {"user_id": answered_id}})
        return httpx.Response(404, json={"result": "error", "msg": "no"})
    return handler


def test_signs_a_short_token_for_the_delivery_email_and_returns_the_key(monkeypatch):
    monkeypatch.setenv("AGORA_CHAT_JWT_KEY", KEY)
    seen: list[httpx.Request] = []
    got = _bridge(_engine(seen)).member_api_key("7")
    assert got == {"email": "user7@chat.test", "api_key": "MEMBERKEY", "user_id": 7}
    lookup, fetch = seen
    assert lookup.headers["authorization"].startswith("Basic ")  # admin key reads the delivery e-mail
    assert "authorization" not in fetch.headers  # the key fetch carries only the token
    form = dict(x.split("=", 1) for x in fetch.content.decode().split("&"))
    claims = jwt.decode(form["token"], KEY, algorithms=["HS256"])
    assert claims["email"] == "ann+agora@example.org" and claims["exp"] - claims["iat"] == 60
    assert form["include_profile"] == "true"


def test_refuses_without_a_strong_shared_key(monkeypatch):
    monkeypatch.setenv("AGORA_CHAT_JWT_KEY", "short")
    with pytest.raises(BridgeError) as e:
        _bridge(_engine([])).member_api_key("7")
    assert e.value.status == 503


def test_never_hands_out_a_key_for_another_account(monkeypatch):
    monkeypatch.setenv("AGORA_CHAT_JWT_KEY", KEY)
    with pytest.raises(BridgeError) as e:
        _bridge(_engine([], answered_id=8)).member_api_key("7")
    assert e.value.status == 409


def test_deactivated_chat_account_gets_no_key(monkeypatch):
    monkeypatch.setenv("AGORA_CHAT_JWT_KEY", KEY)
    seen: list[httpx.Request] = []
    with pytest.raises(BridgeError):
        _bridge(_engine(seen, active=False)).member_api_key("7")
    assert len(seen) == 1


@pytest.mark.parametrize("own", ["Admin@chat.test", "bot@chat.test"])
def test_agoras_own_chat_accounts_are_never_a_members(monkeypatch, own):
    """A member who joined with the administrator's address must not be linked to that account, nor get or rotate its key."""
    monkeypatch.setenv("AGORA_CHAT_JWT_KEY", KEY)
    seen: list[httpx.Request] = []

    def engine(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.method == "GET":
            return httpx.Response(200, json={"result": "success", "user": {"user_id": 7, "delivery_email": own, "is_active": True}})
        return httpx.Response(200, json={"result": "success", "api_key": "ADMINKEY", "email": own, "user": {"user_id": 7}})

    b = _bridge(engine)
    for call in (lambda: b.create_user(own, "Owner"), lambda: b.member_api_key("7"), lambda: b.end_user_sessions("7")):
        with pytest.raises(BridgeError) as e:
            call()
        assert e.value.status == 409
    assert {r.method for r in seen} == {"GET"}  # nothing was created, fetched or rotated
