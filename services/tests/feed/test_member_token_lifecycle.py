"""Kimi M9 + review M4/L4: a refused MEMBER token sends that member back to "connect your feed" once confirmed; an
admin-token, app-token or chat-engine refusal never does; an outage changes nothing."""
import contextlib

import pytest
from sqlalchemy import select

from agora.core import events
from agora.modules.bridge.http import BridgeError, MemberTokenRejected
from agora.modules.feed import reconnect
from agora.modules.feed.models import FeedLinkState
from tests.conftest import auth


def _boom(status, detail="", member=True):
    cls = MemberTokenRejected if member else BridgeError

    def fn(*a, **k):
        raise cls("mastodon GET /x", status, detail)
    return fn


def _flag(db, user):
    db.expire_all()
    row = db.execute(select(FeedLinkState).where(FeedLinkState.user_id == user.id)).scalar_one_or_none()
    return bool(row and row.needs_reconnect)


class _Store:
    def __init__(self):
        self.deleted: list[str] = []

    def get(self, account_id):
        return None if account_id in self.deleted else "tok"

    def delete(self, account_id):
        self.deleted.append(account_id)


@pytest.fixture
def store(social, monkeypatch):
    s = _Store()
    monkeypatch.setattr(social, "tokens", s, raising=False)
    return s


@pytest.mark.parametrize("status,detail", [(401, "The access token is invalid"),
                                           (401, "The access token was revoked"),
                                           (403, "This action is outside the authorized scope")])
def test_two_refusals_of_the_member_token_mark_reconnect_and_stop_calls(client, social, db, make_user, monkeypatch,
                                                                        store, status, detail):
    me = make_user("Me")
    monkeypatch.setattr(social, "home_timeline", _boom(status, detail))
    r = client.get("/v1/feed/home", headers=auth(me))
    assert r.status_code == 503 and r.json()["code"] == "feed_retry"  # a first refusal is only a strike
    assert not _flag(db, me) and store.deleted == []
    r = client.get("/v1/feed/home", headers=auth(me))
    assert r.status_code == 200 and r.json() == {"items": [], "feed_linked": False}
    assert _flag(db, me) and store.deleted == [me.mastodon_account_id]
    # the token is not used again, not even once the engine would answer
    monkeypatch.setattr(social, "home_timeline", lambda *a, **k: pytest.fail("engine called with a dead token"))
    assert client.get("/v1/feed/home", headers=auth(me)).json() == {"items": [], "feed_linked": False}
    assert client.get("/v1/feed/bookmarks", headers=auth(me)).json() == {"items": [], "feed_linked": False}
    assert client.get("/v1/feed/for-you", headers=auth(me)).json() == {"items": [], "feed_linked": False}
    r = client.post("/v1/feed/posts", json={"text": "hi"}, headers=auth(me))
    assert r.status_code == 409 and r.json()["code"] == "feed_reconnect" and r.json()["feed_linked"] is False


def test_a_verified_dead_token_is_marked_at_once(client, social, db, make_user, monkeypatch, store):
    me = make_user("Me")
    monkeypatch.setattr(social, "verify_member_token", lambda acct: False, raising=False)
    monkeypatch.setattr(social, "post_status", _boom(401, "The access token was revoked"))
    r = client.post("/v1/feed/posts", json={"text": "hi"}, headers=auth(me))
    assert r.status_code == 409 and r.json()["code"] == "feed_reconnect"
    assert _flag(db, me)


def test_a_one_off_401_on_a_token_the_engine_still_accepts_keeps_the_link(client, social, db, make_user, monkeypatch,
                                                                          store):
    me = make_user("Me")
    monkeypatch.setattr(social, "verify_member_token", lambda acct: True, raising=False)
    monkeypatch.setattr(social, "home_timeline", _boom(401, "The access token is invalid"))
    for _ in range(3):
        assert client.get("/v1/feed/home", headers=auth(me)).status_code == 503
    assert not _flag(db, me) and store.deleted == []


def test_a_success_between_refusals_clears_the_strike(client, social, db, make_user, monkeypatch, store):
    me = make_user("Me")
    monkeypatch.setattr(social, "home_timeline", _boom(401, "The access token is invalid"))
    assert client.get("/v1/feed/home", headers=auth(me)).status_code == 503
    monkeypatch.undo()
    monkeypatch.setattr(social, "tokens", store, raising=False)
    assert client.get("/v1/feed/home", headers=auth(me)).json()["feed_linked"] is True
    monkeypatch.setattr(social, "home_timeline", _boom(401, "The access token is invalid"))
    assert client.get("/v1/feed/home", headers=auth(me)).status_code == 503
    assert not _flag(db, me)


@pytest.mark.parametrize("route,attr", [("/v1/feed/home", "home_timeline"), ("/v1/feed/posts/s1", "status_as")])
def test_admin_token_or_chat_engine_refusals_never_blame_the_member(client, social, db, make_user, monkeypatch, store,
                                                                    route, attr):
    me = make_user("Me")
    monkeypatch.setattr(social, attr, _boom(401, "The access token is invalid", member=False))
    for _ in range(3):
        try:
            r = client.get(route, headers=auth(me))
            assert r.status_code >= 400
        except BridgeError:
            pass  # the test client re-raises unhandled server errors
    assert not _flag(db, me) and store.deleted == []


def test_a_chat_engine_refusal_during_discuss_never_marks(client, social, chat, db, make_user, monkeypatch, store):
    me = make_user("Me")
    for name in ("create_stream", "ensure_stream", "add_members", "send_message"):
        if hasattr(chat, name):
            monkeypatch.setattr(chat, name, _boom(401, "Invalid API key", member=False))
    with contextlib.suppress(Exception):  # whatever the route does, the member is not marked
        client.post("/v1/feed/posts/s1/discuss", headers=auth(me))
    assert not _flag(db, me) and store.deleted == []


def test_engine_outage_does_not_unlink(client, social, db, make_user, monkeypatch):
    me = make_user("Me")
    for exc in (_boom(503, "down"), _boom(500), _boom(502), lambda *a, **k: (_ for _ in ()).throw(TimeoutError())):
        monkeypatch.setattr(social, "home_timeline", exc)
        try:
            r = client.get("/v1/feed/home", headers=auth(me))
            assert r.status_code >= 500
        except (BridgeError, TimeoutError):
            pass  # the test client re-raises unhandled server errors
        assert not _flag(db, me)
    monkeypatch.undo()
    r = client.get("/v1/feed/home", headers=auth(me))
    assert r.status_code == 200 and r.json()["feed_linked"] is True


def test_ordinary_403_is_not_a_token_failure(client, social, db, make_user, monkeypatch):
    me = make_user("Me")
    monkeypatch.setattr(social, "home_timeline", _boom(403, "Forbidden"))
    for _ in range(2):
        assert client.get("/v1/feed/home", headers=auth(me)).status_code >= 400
    assert not _flag(db, me)


def test_safety_actions_while_marked_say_how_to_get_a_post_down(client, social, db, make_user):
    me = make_user("Me")
    reconnect.mark(db, me.id, "token_rejected")
    db.commit()
    for method, path in (("DELETE", "/v1/feed/posts/s1"), ("DELETE", "/v1/feed/posts/s1/like"),
                         ("DELETE", "/v1/feed/posts/s1/repost"), ("DELETE", "/v1/feed/posts/s1/bookmark"),
                         ("DELETE", f"/v1/feed/follow/{me.id}")):
        r = client.request(method, path, headers=auth(me))
        assert r.status_code == 409 and r.json()["code"] == "feed_reconnect", path
        assert "report it" in r.json()["detail"]


def test_reconnecting_clears_the_mark_and_only_that_member_is_affected(client, social, db, make_user, monkeypatch):
    me, other = make_user("Me"), make_user("Other")
    monkeypatch.setattr(social, "verify_member_token", lambda acct: False, raising=False)
    monkeypatch.setattr(social, "home_timeline", _boom(401, "The access token is invalid"))
    client.get("/v1/feed/home", headers=auth(me))
    assert _flag(db, me) and not _flag(db, other)
    monkeypatch.undo()
    assert client.get("/v1/feed/home", headers=auth(other)).json()["feed_linked"] is True
    assert client.get("/v1/feed/home", headers=auth(me)).json()["feed_linked"] is False
    events.publish(db, "account.feed_linked", {"user_id": me.id, "account_id": me.mastodon_account_id})
    db.commit()
    db.expire_all()
    assert client.get("/v1/feed/home", headers=auth(me)).json()["feed_linked"] is True


def test_link_state_is_erased_and_exported_with_the_account(db, make_user):
    from agora.modules.feed import api as feed_api

    me = make_user("Me")
    reconnect.mark(db, me.id, "token_rejected")
    reconnect.mark(db, me.id, "token_rejected")  # an upsert: a second mark never fails on the unique user_id
    db.commit()
    assert feed_api.export_user_data(db, me.id)["link_state"]["needs_reconnect"] is True
    feed_api.delete_user_data(db, me.id)
    db.commit()
    assert db.execute(select(FeedLinkState).where(FeedLinkState.user_id == me.id)).first() is None


def test_the_real_bridge_raises_member_token_rejected_only_for_member_tokens():
    import httpx

    from agora.modules.bridge.mastodon_client import MastodonBridge

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "The access token is invalid"})

    store = _Store()
    b = MastodonBridge("http://engine", "admin-tok", store, transport=httpx.MockTransport(handler))
    with pytest.raises(MemberTokenRejected):
        b.home_timeline("acct1")  # the member's own token
    with pytest.raises(BridgeError) as e:
        b.public_timeline()  # no member: the admin token
    assert not getattr(e.value, "member_token", False)
    assert b.verify_member_token("acct1") is False
