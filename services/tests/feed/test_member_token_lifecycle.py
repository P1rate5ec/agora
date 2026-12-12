"""Kimi M9: an expired or revoked member token sends the member back to "connect your feed"; an outage does not."""
import pytest
from sqlalchemy import select

from agora.core import events
from agora.modules.bridge.http import BridgeError
from agora.modules.feed.models import FeedLinkState
from tests.conftest import auth


def _boom(status, detail=""):
    def fn(*a, **k):
        raise BridgeError("mastodon GET /x", status, detail)
    return fn


def _flag(db, user):
    db.expire_all()
    row = db.execute(select(FeedLinkState).where(FeedLinkState.user_id == user.id)).scalar_one_or_none()
    return bool(row and row.needs_reconnect)


@pytest.mark.parametrize("status,detail", [(401, "The access token is invalid"),
                                           (401, "The access token was revoked"),
                                           (403, "This action is outside the authorized scope")])
def test_rejected_token_marks_reconnect_and_stops_calls(client, social, db, make_user, monkeypatch, status, detail):
    me = make_user("Me")
    monkeypatch.setattr(social, "home_timeline", _boom(status, detail))
    r = client.get("/v1/feed/home", headers=auth(me))
    assert r.status_code == 200 and r.json() == {"items": [], "feed_linked": False}
    assert _flag(db, me)
    # the token is not used again, not even once the engine would answer
    monkeypatch.setattr(social, "home_timeline", lambda *a, **k: pytest.fail("engine called with a dead token"))
    assert client.get("/v1/feed/home", headers=auth(me)).json() == {"items": [], "feed_linked": False}
    assert client.get("/v1/feed/bookmarks", headers=auth(me)).json() == {"items": [], "feed_linked": False}
    r = client.post("/v1/feed/posts", json={"text": "hi"}, headers=auth(me))
    assert r.status_code == 409 and r.json()["code"] == "feed_reconnect" and r.json()["feed_linked"] is False


def test_write_with_revoked_token_answers_reconnect_and_persists_the_mark(client, social, db, make_user, monkeypatch):
    me = make_user("Me")
    monkeypatch.setattr(social, "post_status", _boom(401, "The access token was revoked"))
    r = client.post("/v1/feed/posts", json={"text": "hi"}, headers=auth(me))
    assert r.status_code == 409 and r.json()["code"] == "feed_reconnect"
    assert _flag(db, me)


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
    assert client.get("/v1/feed/home", headers=auth(me)).status_code >= 400
    assert not _flag(db, me)


def test_reconnecting_clears_the_mark_and_only_that_member_is_affected(client, social, db, make_user, monkeypatch):
    me, other = make_user("Me"), make_user("Other")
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
