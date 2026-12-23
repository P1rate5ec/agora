""""Sign out everywhere" tells the member the truth about the chat and feed engines, and ends what it can.

Before: both engines were always reported "not_supported" and nothing was tried. Now the bridge capability decides,
a bridge that is present but not configured says so, and the answer carries plain words for the member.
"""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core import bridge as core_bridge
from agora.core import sideeffects
from agora.core.ids import utcnow
from agora.core.sideeffects import SideEffect
from agora.modules.security import keycloak, signout
from tests.conftest import auth


@pytest.fixture
def kc():
    fake = keycloak.FakeKeycloakAdmin(seed=False)
    keycloak.set_admin(fake)
    yield fake
    keycloak.set_admin(None)


@pytest.fixture
def member(make_user):
    return make_user("Ada", keycloak_sub="sub-ada")


class FeedStub:
    def __init__(self) -> None:
        self.revoked: list[str] = []

    def revoke_user_tokens(self, account_id: str) -> dict:
        self.revoked.append(account_id)
        return {"revoked": True, "forgotten": True}


class ChatStub:
    def __init__(self, configured: bool = True) -> None:
        self.ended: list[str] = []
        self.configured = configured

    def member_signout_supported(self) -> bool:
        return self.configured

    def end_user_sessions(self, zulip_user_id: str) -> dict:
        self.ended.append(zulip_user_id)
        return {"rotated": True}


def _out(client, member):
    r = client.post("/v1/security/sign-out-everywhere", headers=auth(member))
    assert r.status_code == 200, r.text
    return r.json()


def test_feed_token_is_revoked_and_the_member_is_told_it_is_done(client, db, kc, member, monkeypatch, social):
    stub = FeedStub()
    monkeypatch.setattr(core_bridge, "get_social_bridge", lambda: stub)
    monkeypatch.setattr(signout, "get_social_bridge", lambda: stub)
    out = _out(client, member)
    assert out["feed"] == "queued" and stub.revoked == [member.mastodon_account_id]  # the outbox ran after commit
    assert "Your feed is being signed out" not in " ".join(out["still_open"])  # done, so not listed as still open


def test_chat_without_the_shared_key_is_reported_not_configured_and_nothing_is_queued(client, db, kc, member, monkeypatch):
    stub = ChatStub(configured=False)
    monkeypatch.setattr(signout, "get_chat_bridge", lambda: stub)
    out = _out(client, member)
    assert out["chat"] == "not_configured" and stub.ended == []
    assert out["complete"] is False and any("set up to end it" in s for s in out["still_open"])
    assert db.scalar(select(SideEffect).where(SideEffect.kind == signout.ENGINE_KIND)) is None


def test_an_engine_that_cannot_be_signed_out_is_named_in_plain_words(client, db, kc, member):
    out = _out(client, member)  # the test bridges offer neither capability
    assert out["chat"] == "not_supported" and out["feed"] == "not_supported"
    assert out["complete"] is False and len(out["still_open"]) == 2
    assert not any(word in " ".join(out["still_open"]).lower() for word in ("zulip", "mastodon", "engine"))


def test_everything_ended_says_so_once_both_engines_can_be_signed_out(client, db, kc, member, monkeypatch):
    chat, feed = ChatStub(), FeedStub()
    monkeypatch.setattr(signout, "get_chat_bridge", lambda: chat)
    monkeypatch.setattr(signout, "get_social_bridge", lambda: feed)
    out = _out(client, member)
    assert (out["chat"], out["feed"]) == ("queued", "queued")
    assert out["complete"] is True and out["still_open"] == []
    assert out["message"] == "Signed out everywhere. Sign in again to keep using Agora."
    assert chat.ended == [member.zulip_user_id] and feed.revoked == [member.mastodon_account_id]


def test_a_late_chat_sign_out_never_ends_the_key_of_the_new_sign_in(client, db, kc, member, monkeypatch, chat):
    """The engine is down at "sign out everywhere"; the member signs in again before the outbox retries."""
    class Engine(ChatStub):
        down, key = True, "OLD"

        def end_user_sessions(self, zulip_user_id: str) -> dict:
            if self.down:
                raise RuntimeError("engine down")
            self.key = "NEW"
            return super().end_user_sessions(zulip_user_id)

        def member_api_key(self, zulip_user_id: str) -> dict:
            return {"email": "u@chat.test", "api_key": self.key, "user_id": 42}

    from agora.modules.chat import session

    engine = Engine()
    monkeypatch.setattr(signout, "get_chat_bridge", lambda: engine)
    monkeypatch.setattr(session, "get_chat_bridge", lambda: engine)
    monkeypatch.setenv("AGORA_CHAT_PUBLIC_URL", "https://chat.example.org")
    _out(client, member)
    assert client.post("/v1/chat/session", headers=auth(member)).status_code == 502  # the old key is not handed out
    engine.down = False
    phone = client.post("/v1/chat/session", headers=auth(member)).json()["api_key"]
    db.expire_all()
    sideeffects.run_pending(db, utcnow() + timedelta(hours=2))
    assert phone == engine.key == "NEW" and len(engine.ended) == 1
