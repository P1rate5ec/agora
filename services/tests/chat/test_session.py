"""POST /v1/chat/session: the member's own chat key for the phone app (one Agora sign-in, no engine login)."""
from __future__ import annotations

from agora.modules.chat import session
from tests.conftest import auth


def _keys(chat, monkeypatch, answer=None, error=None):
    calls: list[str] = []

    def member_api_key(zulip_user_id: str) -> dict:
        calls.append(zulip_user_id)
        if error:
            raise error
        return answer or {"email": "user42@chat.test", "api_key": "KEY", "user_id": 42}

    monkeypatch.setattr(chat, "member_api_key", member_api_key, raising=False)
    monkeypatch.setenv("AGORA_CHAT_PUBLIC_URL", "https://chat.example.org/")
    return calls


def test_member_gets_their_own_chat_key_never_cached(client, make_user, chat, monkeypatch):
    calls = _keys(chat, monkeypatch)
    ann = make_user("Ann")
    r = client.post("/v1/chat/session", headers=auth(ann))
    assert r.status_code == 200 and r.headers["cache-control"] == "private, no-store"
    body = r.json()
    assert body == {"realm_url": "https://chat.example.org", "email": "user42@chat.test",
                    "user_id": 42, "api_key": "KEY"}
    assert calls == [ann.zulip_user_id]  # only ever the caller's own account


def test_no_chat_account_yet_is_409_in_plain_words(client, db, make_user, chat, monkeypatch):
    _keys(chat, monkeypatch)
    ann = make_user("Ann")
    ann.zulip_user_id = None
    db.commit()
    r = client.post("/v1/chat/session", headers=auth(ann))
    assert r.status_code == 409 and r.json()["detail"] == session.NOT_READY


def test_server_without_chat_keys_is_503(client, make_user, chat, monkeypatch):
    monkeypatch.delattr(type(chat), "member_api_key", raising=False)
    r = client.post("/v1/chat/session", headers=auth(make_user("Ann")))
    assert r.status_code == 503 and r.json()["detail"] == session.UNAVAILABLE


def test_engine_failure_is_502_without_details(client, make_user, chat, monkeypatch, caplog):
    from agora.modules.bridge.http import BridgeError

    _keys(chat, monkeypatch, error=BridgeError("zulip POST /jwt/fetch_api_key", 401, "Invalid JSON Web Token"))
    ann = make_user("Ann")
    r = client.post("/v1/chat/session", headers=auth(ann))
    assert r.status_code == 502 and r.json()["detail"] == session.UNREACHABLE
    assert "Invalid JSON" not in r.text and "user42" not in caplog.text


def test_rate_limited(client, make_user, chat, monkeypatch):
    _keys(chat, monkeypatch)
    monkeypatch.setattr(session, "LIMIT", 2)
    ann = make_user("Ann")
    codes = [client.post("/v1/chat/session", headers=auth(ann)).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_ai_agents_never_get_a_chat_key(client, make_user, chat, monkeypatch):
    _keys(chat, monkeypatch)
    bot = make_user("Helper", is_agent=True)
    assert client.post("/v1/chat/session", headers=auth(bot)).status_code == 403
