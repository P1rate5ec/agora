"""What two people both list is named on match cards by default (overlap.py), and nothing else. Real profile module."""
from __future__ import annotations

import pytest

from agora.modules.matching import api as matching_api
from agora.modules.matching import overlap
from tests.conftest import auth

URL = "/v1/matching/overlap"
COMMON = {"fields": ["Physics", "Biology"], "methods": ["Microscopy", "secret assay"], "topics": ["Aging", "dark horse"]}


def _profile(client, u, **kw):
    r = client.patch("/v1/profile/me", json=kw, headers=auth(u))
    assert r.status_code == 200, r.text


@pytest.fixture
def pair(client, db, make_user):
    """Same bio. Bob lists more than Ana does, and both list items in their own words."""
    ana, bob = make_user("Ana"), make_user("Bob")
    _profile(client, ana, bio="cells and light", languages=["english"], **COMMON)
    _profile(client, bob, bio="cells and light", languages=["english"], open_questions=["why do cells age"],
             **{**COMMON, "methods": [*COMMON["methods"], "CRISPR"]})
    for u in (ana, bob):
        matching_api.refresh_fingerprint(db, u.id)
    db.commit()
    return ana, bob


def _card(client, viewer, other):
    items = client.get("/v1/matching/suggestions", headers=auth(viewer)).json()["items"]
    return next(i for i in items if i["user_id"] == other.id)


def _said(card) -> str:
    return str({k: v for k, v in card.items() if k not in ("user_id", "display_name")}).lower()


def test_a_card_names_what_both_list_and_nothing_else(client, pair):
    ana, bob = pair
    card = _card(client, ana, bob)
    assert card["shared_methods"] == ["microscopy"] and card["shared_topics"] == ["aging"]
    assert card["why"].startswith("You both use microscopy")
    assert {i["kind"] for i in card["evidence"]} == {"methods", "topics", "fields"}
    assert "you both work in physics" in _said(card) and "biology" not in _said(card)  # not in the shared list
    for word in ("crispr", "secret assay", "dark horse", "why do cells age", "cells and light"):
        assert word not in _said(card)  # only theirs, or in their own words, or another field of the profile
    assert card["fields"] == []  # the profile itself stays as closed as it was


def test_off_for_one_member_and_personal(client, make_user, pair):
    ana, bob = pair
    assert client.get(URL).status_code == 401
    assert client.get(URL, headers=auth(bob)).json() == {"enabled": True, "shown": True}
    assert client.put(URL, json={}, headers=auth(bob)).status_code == 422
    assert client.put(URL, json={"shown": False}, headers=auth(bob)).json() == {"enabled": True, "shown": False}
    assert client.get(URL, headers=auth(ana)).json()["shown"] is True
    assert "microscopy" not in _said(_card(client, ana, bob)) and "physics" not in _said(_card(client, ana, bob))
    assert "microscopy" in _said(_card(client, bob, ana))  # Bob's own choice is about Bob
    agent = make_user("Bot", is_agent=True)
    assert client.put(URL, json={"shown": True}, headers=auth(agent)).status_code == 403


@pytest.mark.parametrize("level", ["private", "followers"])
def test_a_field_kept_closer_is_never_named(client, db, pair, level):
    ana, bob = pair
    _profile(client, bob, visibility={"methods": level})
    matching_api.refresh_fingerprint(db, bob.id)
    db.commit()
    assert "microscopy" not in _said(_card(client, ana, bob))


def test_the_saved_list_follows_the_same_rule(client, pair):
    ana, bob = pair
    assert client.post(f"/v1/matching/suggestions/{bob.id}/save", headers=auth(ana)).status_code == 200
    saved = client.get("/v1/matching/saved", headers=auth(ana)).json()["items"][0]
    assert "microscopy" in saved["why"] and "crispr" not in saved["why"]
    client.put(URL, json={"shown": False}, headers=auth(bob))
    assert "microscopy" not in client.get("/v1/matching/saved", headers=auth(ana)).json()["items"][0]["why"]


def test_not_for_younger_members(client, db, make_user, pair, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    _ana, bob = pair
    kid, kim = (make_user(n, adult_confirmed=False, age_checked=True) for n in ("Kid", "Kim"))
    for u in (kid, kim):
        _profile(client, u, bio="cells and light", languages=["english"], **COMMON)
        matching_api.refresh_fingerprint(db, u.id)
    db.commit()
    assert client.get(URL, headers=auth(kid)).json() == {"enabled": False}
    assert client.put(URL, json={"shown": True}, headers=auth(kid)).status_code == 404
    from agora.modules.matching.fingerprint import get_fingerprint

    fps = [get_fingerprint(db, u.id) for u in (kid, bob)]
    assert list(overlap.shared(db, get_fingerprint(db, kim.id), fps)) == [bob.id]


def test_switched_off_for_the_whole_server(client, pair, monkeypatch):
    ana, bob = pair
    monkeypatch.setenv(overlap.OVERLAP_ENV, "off")
    assert client.get(URL, headers=auth(bob)).json() == {"enabled": False}
    assert client.put(URL, json={"shown": False}, headers=auth(bob)).status_code == 404
    assert "microscopy" not in _said(_card(client, ana, bob))


def test_export_and_delete(client, db, pair):
    _ana, bob = pair
    assert matching_api.export_user_data(db, bob.id)["overlap_shown_on_cards"] is None  # never changed
    client.put(URL, json={"shown": False}, headers=auth(bob))
    assert matching_api.export_user_data(db, bob.id)["overlap_shown_on_cards"] is False
    matching_api.delete_user_data(db, bob.id)
    assert overlap.export_for(db, bob.id) is None
