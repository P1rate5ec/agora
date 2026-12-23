"""Why Discover is empty (emptystate.py): the true reason, useful next steps, and nothing about other people."""
from __future__ import annotations

import json
import re

import pytest

from agora.modules.matching import api, emptystate, emptytexts, newfit, service
from tests.conftest import auth
from tests.matching.fixtures import BIOLOGIST, ECONOMIST, PHYSICIST

FULL = {**PHYSICIST, "open_questions": ["How do polymers age?"]}


@pytest.fixture
def member(db, make_user, world):
    def _member(name, profile, **kw):
        u = make_user(name, **kw)
        world.profiles[u.id] = dict(profile)
        api.refresh_fingerprint(db, u.id)
        db.commit()
        return u

    return _member


def _get(client, user, lang="en"):
    r = client.get("/v1/matching/empty-state", params={"lang": lang}, headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()


def _kinds(rows):
    return [r["kind"] for r in rows]


def test_an_empty_profile_is_the_reason_when_it_is(client, make_user, world):
    u = make_user("Ana")
    out = _get(client, u)
    assert out["reason"] == "profile_thin" and out["facts"] == []
    first = out["steps"][0]
    assert first["kind"] == "complete_profile" and first["path"] == "/profile/edit?section=research"
    assert [p["key"] for p in first["parts"]] == ["fields", "topics", "methods", "bio", "open_questions", "works"]
    assert _kinds(out["steps"]) == ["complete_profile", "communities", "questions", "check_again"]


def test_a_profile_hidden_from_matching_says_so(client, db, member, monkeypatch):
    from agora.modules.matching import deps

    u = member("Ana", FULL)
    monkeypatch.setattr(deps, "hidden_from_matching", lambda _db, uid: True)
    api.refresh_fingerprint(db, u.id)
    db.commit()
    out = _get(client, u)
    assert out["reason"] == "profile_hidden"
    assert out["steps"][0]["kind"] == "open_profile" and out["steps"][0]["path"] == "/settings/privacy"


def test_first_member_of_a_small_server(client, member):
    u = member("Ana", FULL)
    out = _get(client, u)
    assert out["reason"] == "few_members" and _kinds(out["facts"]) == ["field_few", "filters"]
    q = next(s for s in out["steps"] if s["kind"] == "questions")
    assert q["path"] == "/questions?field=Physics" and "Physics" in q["label"]
    assert next(s for s in out["steps"] if s["kind"] == "complete_profile")["parts"][0]["key"] == "works"


def test_people_left_means_say_so(client, member):
    u = member("Ana", FULL)
    member("Ben", BIOLOGIST)
    out = _get(client, u)
    assert out["reason"] == "more_people" and _kinds(out["steps"]) == ["show_more"]


def test_skips_and_saves_are_counted_and_all_skips_can_be_undone(client, db, member, monkeypatch):
    monkeypatch.setattr(emptystate, "FEW_MEMBERS", 2)
    u = member("Ana", FULL)
    others = [member(f"B{i}", BIOLOGIST) for i in range(3)]
    for o in others[:2]:
        service.skip(db, u.id, o.id)
    service.save(db, u.id, others[2].id)
    db.commit()
    out = _get(client, u)
    assert out["reason"] == "all_seen"
    facts = {f["kind"]: f for f in out["facts"]}
    assert facts["skipped"]["text"] == "You skipped 2 people in the last 90 days." and facts["saved"]["count"] == 1
    assert facts["saved"]["text"] == "1 person is in Saved for later."
    assert next(s for s in out["steps"] if s["kind"] == "undo_skips")["count"] == 2
    assert client.delete("/v1/matching/skips", headers=auth(u)).json() == {"ok": True, "restored": 2}
    assert client.delete("/v1/matching/skips", headers=auth(u)).json() == {"ok": True, "restored": 0}
    db.expire_all()
    assert {c["user_id"] for c in service.suggestions(db, u.id)} == {o.id for o in others[:2]}
    assert _get(client, u)["reason"] == "more_people"


def test_a_block_looks_like_nobody_there(client, db, member, world, monkeypatch):
    """The answer after somebody blocked the member must not differ from the one when nobody blocked but the list is
    empty for another reason they cannot see (here: no language in common)."""
    monkeypatch.setattr(emptystate, "FEW_MEMBERS", 1)
    u = member("Ana", FULL)
    o = member("Ben", {**BIOLOGIST, "languages": ["fi"]})
    by_language = _get(client, u)
    world.profiles[o.id]["languages"] = ["en"]
    api.refresh_fingerprint(db, o.id)
    world.block(o.id, u.id)
    db.commit()
    assert _get(client, u) == by_language and by_language["reason"] == "no_fit"


def test_no_number_about_other_people(client, member, monkeypatch):
    """With two, three or four others in the field the answer is word for word the same as with none."""
    monkeypatch.setattr(service, "ranked", lambda *_a, **_k: service.Ranked([], 0, set()))
    u = member("Ana", FULL)
    alone = _get(client, u)
    for i in range(emptystate.FEW_IN_FIELD - 1):
        member(f"P{i}", PHYSICIST)
        assert _get(client, u) == alone
    member("Fifth", PHYSICIST)
    now = _get(client, u)
    assert "field_few" in _kinds(alone["facts"]) and "field_few" not in _kinds(now["facts"])
    assert not re.search(r"\d", json.dumps([now["title"], now["text"], [f["text"] for f in now["facts"]]]))


def test_people_who_cannot_be_reached_do_not_count(client, db, member, monkeypatch):
    monkeypatch.setattr(service, "ranked", lambda *_a, **_k: service.Ranked([], 0, set()))
    u = member("Ana", FULL)
    for i in range(6):
        member(f"P{i}", PHYSICIST).status = "banned"
    db.commit()
    assert "field_few" in _kinds(_get(client, u)["facts"])


def test_the_notice_is_offered_only_where_it_exists(client, member, monkeypatch):
    u = member("Ana", FULL)
    out = _get(client, u)
    assert "new_fit_notice" not in _kinds(out["steps"]) and out["new_fit"] == {"enabled": False}
    monkeypatch.setenv(newfit.NEW_FIT_ENV, "on")
    assert "new_fit_notice" in _kinds(_get(client, u)["steps"])
    client.put("/v1/matching/new-fit", headers=auth(u), json={"wanted": True})
    out = _get(client, u)
    assert "new_fit_notice" not in _kinds(out["steps"]) and "notice_on" in _kinds(out["facts"])
    assert out["new_fit"] == {"enabled": True, "wanted": True}


def test_french(client, member):
    u = member("Ana", ECONOMIST)
    out = _get(client, u, "fr")
    assert out["title"] == "Agora est encore petit" and "Il manque encore" in json.dumps(out, ensure_ascii=False)
    assert client.get("/v1/matching/empty-state?lang=de", headers=auth(u)).status_code == 422


def test_both_languages_say_the_same_things():
    for table in (emptytexts.REASONS, emptytexts.FACTS, emptytexts.STEPS, emptytexts.PARTS):
        assert set(table["en"]) == set(table["fr"])
        for key, en in table["en"].items():
            holes = [set(re.findall(r"{\w+}", " ".join([t] if isinstance(t, str) else t))) for t in (en, table["fr"][key])]
            assert holes[0] == holes[1], key
