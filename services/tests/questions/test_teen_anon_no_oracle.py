"""Review 2 finding 1: the teen rule on ANONYMOUS content must not depend on any relation between viewer and author.

Before the fix an adult saw a younger member's anonymous posts while they were connected or shared a group the
younger member chose. Both relations are the viewer's to change (disconnect, leave the group), so an adult connected to
several younger members could drop one and watch which anonymous posts vanished: that named the author
(/tmp/review2/test_teen_oracle.py). Now anonymous content is decided by age class only: an adult never sees a
younger member's anonymous content; younger members see it as before.

The property test builds one world, snapshots every Questions read path as the adult sees it, changes the relation
(disconnect / leave the group) and asserts the full JSON is identical.
"""
from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import auth
from tests.questions.helpers import BASE, answer, ask, connect, get, listing, notes, teen

SORTS = ("hot", "new", "top", "active", "unanswered", "controversial")
SCOPES = ("all", "home", "following", "saved", "mine")


@pytest.fixture(autouse=True)
def _open_from_13(monkeypatch):
    """This file is about younger (13-17) members, who are members only while the minimum age is 13 (default 18)."""
    monkeypatch.setenv("AGORA_MIN_AGE", "13")


def _teen_group(client, adult, kid) -> str:
    """A group the younger member made and let the adult into personally (teen_pair_allowed holds)."""
    g = client.post("/v1/groups", json={"name": "Teen kelp club"}, headers=auth(kid)).json()
    jr = client.post(f"/v1/groups/{g['id']}/join-requests", json={"note": ""}, headers=auth(adult)).json()
    r = client.post(f"/v1/groups/{g['id']}/join-requests/{jr['id']}/approve", headers=auth(kid))
    assert r.status_code == 200, r.text
    return g["id"]


def _relate(client, db, relation: str, adult, kid) -> str | None:
    if relation == "connection":
        connect(db, adult, kid)
        return None
    return _teen_group(client, adult, kid)


def _unrelate(client, relation: str, adult, kid, group_id: str | None) -> None:
    if relation == "connection":
        r = client.delete(f"/v1/requests/connections/{kid.id}", headers=auth(adult))
        assert r.status_code == 204, r.text
    else:
        r = client.post(f"/v1/groups/{group_id}/leave", headers=auth(adult))
        assert r.status_code in (200, 204), r.text


def _allowed(db, a, b) -> bool:
    from agora.modules.moderation import api as mod

    db.expire_all()
    return bool(mod.teen_pair_allowed(db, a.id, b.id))


# ---------------------------------------------------------------- the reviewer's PoC, inverted (both relations)
@pytest.mark.parametrize("relation", ["connection", "group"])
def test_changing_a_relation_never_reveals_which_younger_member_wrote_anonymously(client, db, make_user, relation):
    kid, other_kid, adult = teen(make_user, "Kid"), teen(make_user, "Kid2"), make_user("Adult")
    g1 = _relate(client, db, relation, adult, kid)
    _relate(client, db, relation, adult, other_kid)
    assert _allowed(db, adult, kid) and _allowed(db, adult, other_kid)
    q1 = ask(client, kid, title="Anonymous question about kelp cultures one", anonymous=True)
    q2 = ask(client, other_kid, title="Anonymous question about kelp cultures two", anonymous=True)
    before = {i["id"] for i in listing(client, adult, sort="new")}
    assert q1["id"] not in before and q2["id"] not in before  # an adult never sees a younger member's anon post
    get(client, adult, q1["id"], expect=404)
    _unrelate(client, relation, adult, kid, g1)
    assert not _allowed(db, adult, kid)
    after = {i["id"] for i in listing(client, adult, sort="new")}
    assert before == after
    get(client, adult, q1["id"], expect=404)
    get(client, adult, q2["id"], expect=404)
    # younger members still see each other's anonymous questions, without any relation
    assert q1["id"] in {i["id"] for i in listing(client, other_kid, sort="new")}
    assert get(client, other_kid, q1["id"])["author"]["user_id"] is None


def test_adults_named_content_still_follows_the_teen_rule(client, db, make_user):
    """Only ANONYMOUS content changed: a younger member's NAMED question still shows to an adult they connected with."""
    kid, adult, stranger = teen(make_user, "Kid"), make_user("Adult"), make_user("Stranger")
    connect(db, adult, kid)
    q = ask(client, kid, title="Named question about kelp cultures here")
    get(client, adult, q["id"])
    get(client, stranger, q["id"], expect=404)


def test_younger_members_still_read_adults_anonymous_content(client, db, make_user):
    kid, adult = teen(make_user, "Kid"), make_user("Adult")
    q = ask(client, adult, title="Anonymous adult question about kelp tanks", anonymous=True)
    assert get(client, kid, q["id"])["author"]["anonymous"] is True


# ---------------------------------------------------------------- property: full-JSON diff before/after
def _view(client, db, adult, qids: dict[str, str]) -> dict[str, Any]:
    from agora.modules.questions import api as qapi

    def status_and_body(path: str, **params) -> tuple[int, Any]:
        r = client.get(path, params=params, headers=auth(adult))
        return r.status_code, r.json()

    out: dict[str, Any] = {
        "lists": {f"{scope}/{srt}": listing(client, adult, scope=scope, sort=srt) for scope in SCOPES for srt in SORTS},
        "community": listing(client, adult, c="kelp", sort="new"),
        "text": listing(client, adult, q="kelp", sort="new"),
        "detail": {k: status_and_body(f"{BASE}/{qid}") for k, qid in qids.items()},
        "detail_sorts": {s: status_and_body(f"{BASE}/{qids['adult_named']}", sort=s)
                         for s in ("best", "top", "new", "old", "controversial")},
        "similar": status_and_body(f"{BASE}/similar", title="kelp cultures tanks"),
        "search": status_and_body("/v1/search", q="kelp", type="questions"),
        # global search across types: only the questions part (the group itself legitimately changes state)
        "search_all": [r for r in client.get("/v1/search", params={"q": "kelp"}, headers=auth(adult)).json()["results"]
                       if r["type"] == "questions"],
        "communities": status_and_body(f"{BASE}/communities"),
        "community_page": status_and_body(f"{BASE}/communities/kelp"),
        "topics": status_and_body(f"{BASE}/topics"),
        "notes": sorted((n.kind, n.title, n.body, str(n.data)) for n in notes(db, adult)),
    }
    exp = qapi.export_user_data(db, adult.id)
    out["export"] = {k: exp[k] for k in ("posts", "questions")}
    return out


def _request_community(client, owner, slug: str = "kelp") -> None:
    r = client.post(f"{BASE}/communities", json={"slug": slug, "name": "Kelp", "description": "Kelp research",
                                                  "rules": "", "fields": []}, headers=auth(owner))
    assert r.status_code == 201, r.text


@pytest.mark.parametrize("relation", ["connection", "group"])
def test_adult_json_is_identical_before_and_after_changing_the_relation(client, db, make_user, relation):
    kid, kid2, adult = teen(make_user, "Kid"), teen(make_user, "Kid2"), make_user("Adult")
    other_adult, mod = make_user("OtherAdult"), make_user("Mod")
    # an approved community, so community counts and pages are part of the diff
    _request_community(client, other_adult)
    r = client.post(f"{BASE}/staff/communities/kelp/review", json={"approve": True, "note": ""},
                    headers=auth(mod, "moderator"))
    assert r.status_code == 200, r.text
    for u in (adult, kid):
        assert client.put(f"{BASE}/communities/kelp/join", json={"on": True}, headers=auth(u)).status_code == 200
    gid = _relate(client, db, relation, adult, kid)
    assert _allowed(db, adult, kid)

    # the adult's own named question (the younger member may reach them, so may answer it anonymously)
    qa = ask(client, adult, title="Named adult question on kelp cultures in tanks", community="kelp")
    # another adult's anonymous question, and the younger member's own anonymous questions
    qx = ask(client, other_adult, title="Anonymous adult question about kelp cultures", anonymous=True)
    qk = ask(client, kid, title="Anonymous younger question about kelp cultures", anonymous=True, community="kelp")
    qk2 = ask(client, kid2, title="Second anonymous younger question about kelp", anonymous=True)
    # the younger member writes anonymously everywhere they can
    a1 = answer(client, kid, qa["id"], body="Kelp likes cold water, anonymous answer", anonymous=True)["post_id"]
    answer(client, kid, qa["id"], body="And a reply under it", parent_id=a1, kind="reply", anonymous=True)
    a2 = answer(client, kid, qx["id"], body="Anonymous younger answer on the adult question", anonymous=True)
    answer(client, kid2, qk["id"], body="Another younger member answers", anonymous=True)
    # visible activity by adults too, so counts and order have something to compare
    answer(client, other_adult, qa["id"], body="A named adult answer to compare with")
    answer(client, other_adult, qx["id"], body="Named adult answer on the anonymous question")
    assert client.put(f"{BASE}/{qk['id']}/vote", json={"value": 1}, headers=auth(kid2)).status_code == 200
    assert client.put(f"{BASE}/posts/{a2['post_id']}/vote", json={"value": 1},
                      headers=auth(kid2)).status_code == 200
    # the adult was never told about anonymous posts they cannot open
    assert not any(n.data.get("post_id") == a1 for n in notes(db, adult))

    qids = {"adult_named": qa["id"], "adult_anon": qx["id"], "kid_anon": qk["id"], "kid2_anon": qk2["id"]}
    before = _view(client, db, adult, qids)
    assert before["detail"]["kid_anon"][0] == 404 and before["detail"]["kid2_anon"][0] == 404
    assert [p["id"] for p in before["detail"]["adult_named"][1]["answers"] if p["author"]["anonymous"]] == []

    _unrelate(client, relation, adult, kid, gid)
    assert not _allowed(db, adult, kid)
    after = _view(client, db, adult, qids)
    for key in before:
        assert before[key] == after[key], f"{relation}: {key} differs after the relation changed"
