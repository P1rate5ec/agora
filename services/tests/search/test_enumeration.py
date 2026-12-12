"""Pen test #3 regression: walking the member list through /v1/search. Name search keeps working (owner decision),
but it is bounded: 3-character minimum, people-search limits per minute and per day, a result cap, and no prefix
walk of names whose profile the viewer may not discover."""
from __future__ import annotations

import pytest

from agora.modules.profile.models import Profile
from agora.modules.search import limits, people
from tests.conftest import auth


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


def _profile(db, user, **fields):
    vis = fields.pop("visibility", {})
    db.add(Profile(user_id=user.id, display_name=user.display_name, visibility=vis, agent_shareable={}, onboarding={},
                   **fields))
    db.commit()


def _people(client, me, q, **params):
    r = client.get("/v1/search", params={"q": q, "type": "people", **params}, headers=auth(me))
    assert r.status_code == 200, r.text
    return [x["id"] for x in r.json()["results"]]


def test_two_letter_walk_finds_nobody(client, db, make_user):
    me, ada = make_user("Me"), make_user("Ada Lovelace")
    assert _people(client, me, "ad") == []
    assert _people(client, me, "ada") == [ada.id]  # a real name still works


def test_no_prefix_walk_of_a_name_whose_profile_is_not_discoverable(client, db, make_user):
    me, ada = make_user("Me"), make_user("Ada Lovelace")
    _profile(db, ada, bio="secret project")  # bio defaults to connections only: not discoverable by Me
    for prefix in ("lov", "love", "lovel", "lovelac", "ada lov"):
        assert _people(client, me, prefix) == [], prefix
    assert _people(client, me, "lovelace") == [ada.id]
    assert _people(client, me, "Ada Lovelace") == [ada.id]


def test_discoverable_profile_keeps_partial_name_search(client, db, make_user):
    me, ada = make_user("Me"), make_user("Ada Lovelace")
    _profile(db, ada, bio="analytical engines", visibility={"bio": "public"})
    assert _people(client, me, "lov") == [ada.id]


def test_people_search_has_a_per_minute_limit(client, db, make_user, monkeypatch):
    me = make_user("Me")
    monkeypatch.setattr(limits, "PEOPLE_PER_MINUTE", 2)
    codes = [client.get("/v1/search", params={"q": "kim", "type": "people"}, headers=auth(me)).status_code
             for _ in range(3)]
    assert codes == [200, 200, 429]
    body = client.get("/v1/search", params={"q": "kim"}, headers=auth(me)).json()  # type all: other types still work
    assert "people" in body["unavailable"] and "groups" in body["counts"]


def test_people_search_has_a_daily_cap(client, db, make_user, monkeypatch):
    me = make_user("Me")
    monkeypatch.setattr(limits, "PEOPLE_PER_DAY", 2)
    codes = [client.get("/v1/search", params={"q": "kim", "type": "people"}, headers=auth(me)).status_code
             for _ in range(3)]
    assert codes == [200, 200, 429]


def test_result_depth_is_capped(client, db, make_user):
    me = make_user("Me")
    for i in range(people.MAX_PEOPLE + 10):
        make_user(f"Kim {i}")
    assert len(_people(client, me, "kim", limit=50)) == people.MAX_PEOPLE


def test_two_letter_surname_is_found_only_as_a_whole_word(client, db, make_user):
    """Review L2: "Li", "Wu", "Ng" are searchable as exact whole name words, never as prefixes or substrings."""
    me, li, wu, alice = make_user("Me"), make_user("Li"), make_user("Mei Wu"), make_user("Alice Lindqvist")
    assert _people(client, me, "Li") == [li.id]
    assert _people(client, me, "wu") == [wu.id]
    assert _people(client, me, "al") == []  # a prefix of "Alice" is not a word
    r = client.get("/v1/search", params={"q": "Li", "type": "all"}, headers=auth(me)).json()
    assert [x["id"] for x in r["results"]] == [li.id]  # only people, only the whole word
    assert alice.id not in _people(client, me, "Li")
