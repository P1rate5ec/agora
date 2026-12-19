"""Pen test #3, last part: a member's own "appear in search" setting, and people search failing closed when a
safety rule it depends on (blocks, reachability, the opt-out, the daily cap) cannot be read."""
from __future__ import annotations

import types

import pytest

from agora.modules.account import api as account_api
from agora.modules.account import lifecycle
from agora.modules.matching import api as matching_api
from agora.modules.moderation import api as mod_api
from agora.modules.profile.models import Profile
from agora.modules.search import api as search_api
from agora.modules.search import deps, limits
from tests.conftest import auth


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


def _people(client, me, q):
    r = client.get("/v1/search", params={"q": q, "type": "people"}, headers=auth(me))
    assert r.status_code == 200, r.text
    return r.json()


def _ids(body):
    return [x["id"] for x in body["results"]]


def _opt_out(db, user):
    lifecycle.update_privacy(db, user.id, {"appear_in_search": False})
    db.commit()


def test_members_appear_in_search_by_default_and_can_opt_out(client, db, make_user):
    me, ada = make_user("Me"), make_user("Ada Lovelace")
    assert account_api.privacy_prefs(db, ada.id)["appear_in_search"] is True
    assert _ids(_people(client, me, "lovelace")) == [ada.id]
    r = client.put("/v1/account/privacy", json={"appear_in_search": False}, headers=auth(ada))
    assert r.status_code == 200 and r.json()["appear_in_search"] is False
    body = _people(client, me, "lovelace")
    assert body["results"] == [] and body["totals"]["people"] == {"count": 0, "more": False}
    assert _ids(_people(client, me, "Ada Lovelace")) == []
    client.put("/v1/account/privacy", json={"appear_in_search": True}, headers=auth(ada))
    assert _ids(_people(client, me, "lovelace")) == [ada.id]


def test_opt_out_hides_profile_text_meaning_based_two_letter_and_email_hits(client, db, make_user, monkeypatch):
    me, bob, li = make_user("Me"), make_user("Bob Stone"), make_user("Li Wei")
    db.add(Profile(user_id=bob.id, display_name=bob.display_name, bio="coral reef ecology",
                   visibility={"bio": "public"}, agent_shareable={}, onboarding={}))
    db.commit()
    lifecycle.update_privacy(db, bob.id, {"discoverable_by_email": True})
    db.commit()
    monkeypatch.setattr(matching_api, "search_people",
                        lambda db, text, exclude_user_ids=(), limit=20, **kw: [{"user_id": bob.id, "score": 0.9}])
    assert _ids(_people(client, me, "coral")) == [bob.id]
    assert _ids(_people(client, me, bob.email)) == [bob.id]
    assert _ids(_people(client, me, "li")) == [li.id]
    _opt_out(db, bob)
    _opt_out(db, li)
    assert _ids(_people(client, me, "coral")) == []  # neither the profile text nor the meaning-based hit
    assert _ids(_people(client, me, "reef ecology research")) == []
    assert _ids(_people(client, me, bob.email)) == []
    assert _ids(_people(client, me, "li")) == []
    assert search_api.search(db, me.id, "coral", "people")["results"] == []  # other modules' entry point too


def test_opt_out_does_not_hide_the_members_groups_or_other_types(client, db, make_user):
    me, ada = make_user("Me"), make_user("Ada Lovelace")
    _opt_out(db, ada)
    body = client.get("/v1/search", params={"q": "lovelace"}, headers=auth(me)).json()
    assert body["results"] == [] and body["unavailable"] == {}


def test_people_search_is_unavailable_when_the_opt_out_cannot_be_read(client, db, make_user, monkeypatch):
    me = make_user("Me")
    make_user("Ada Lovelace")

    def broken(db, ids):
        raise RuntimeError("down")

    monkeypatch.setattr(account_api, "hidden_from_search_ids", broken)
    body = _people(client, me, "lovelace")
    assert body["results"] == [] and "people" in body["unavailable"]
    monkeypatch.delattr(account_api, "hidden_from_search_ids")  # an account module too old to know the setting
    assert "people" in _people(client, me, "lovelace")["unavailable"]


def test_people_search_is_unavailable_when_blocks_or_reachability_cannot_be_read(client, db, make_user, monkeypatch):
    me = make_user("Me")
    make_user("Ada Lovelace")

    def broken(*a, **kw):
        raise RuntimeError("down")

    with monkeypatch.context() as m:
        m.setattr(mod_api, "blocked_ids", broken)
        body = _people(client, me, "lovelace")
        assert body["results"] == [] and "people" in body["unavailable"]
    with monkeypatch.context() as m:
        m.setattr(mod_api, "reachable_ids", broken)
        assert "people" in _people(client, me, "lovelace")["unavailable"]
    with monkeypatch.context() as m:
        m.setattr(mod_api, "requestable_ids", broken)
        assert _people(client, me, "lovelace")["results"] == []


def test_a_missing_safety_module_is_a_development_mode_only(client, db, make_user, monkeypatch):
    me, ada = make_user("Me"), make_user("Ada Lovelace")
    real = deps.lazy
    monkeypatch.setattr(deps, "lazy", lambda path: None if path == "moderation.api" else real(path))
    assert _ids(_people(client, me, "lovelace")) == [ada.id]  # development stack without moderation
    monkeypatch.setattr(deps, "get_settings", lambda: types.SimpleNamespace(is_production=True))
    body = _people(client, me, "lovelace")
    assert body["results"] == [] and "people" in body["unavailable"]


def test_daily_cap_fails_closed_in_production_when_it_cannot_be_counted(client, db, make_user, monkeypatch):
    me = make_user("Me")

    def broken(*a, **kw):
        raise RuntimeError("down")

    monkeypatch.setattr(mod_api, "allow_action", broken)
    assert client.get("/v1/search", params={"q": "kim", "type": "people"}, headers=auth(me)).status_code == 200
    real = limits.get_settings()
    monkeypatch.setattr(limits, "get_settings", lambda: types.SimpleNamespace(
        is_production=True, secrets_key=real.secrets_key, internal_webhook_secret=real.internal_webhook_secret))
    assert client.get("/v1/search", params={"q": "kim", "type": "people"}, headers=auth(me)).status_code == 429
