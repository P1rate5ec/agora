"""No evidence is never a match, and vectors made in different ways are never compared (textsim.py)."""
from __future__ import annotations

import pytest

from agora.core import embeddings
from agora.core.db import nearest as db_nearest
from agora.modules.matching import api, ranking, service, textsim
from agora.modules.matching.evaluation.multilingual_data import PROFILES
from agora.modules.matching.fingerprint import get_fingerprint
from agora.modules.matching.models import Fingerprint
from tests.conftest import auth

RUSSIAN, CHINESE = PROFILES["Russian"], PROFILES["Chinese"]


def _profile(client, user, **fields):
    r = client.patch("/v1/profile/me", json=fields, headers=auth(user))
    assert r.status_code == 200, r.text


def _people(client, db, make_user, bios, **more):
    out = []
    for i, bio in enumerate(bios):
        u = make_user(f"P{i}")
        _profile(client, u, bio=bio, visibility={"bio": "public"}, **more)
        api.refresh_fingerprint(db, u.id)
        out.append(u)
    db.commit()
    return out


@pytest.mark.parametrize("language", ["Russian", "Chinese", "Arabic", "French", "Hindi"])
def test_same_topic_comes_first_and_strangers_are_no_match(client, db, make_user, language):
    p = PROFILES[language]
    me, twin, stranger = _people(client, db, make_user, [p[0][0], p[0][1], p[1][0]], goals=["collaborator"], languages=["en"])
    assert api.similarity(db, me.id, twin.id) > 0.15 > api.similarity(db, me.id, stranger.id)
    cards = service.suggestions(db, me.id)
    assert cards[0]["user_id"] == twin.id
    assert next(h["user_id"] for h in api.search_people(db, p[0][1], viewer_id=me.id, exclude_user_ids=[me.id])) == twin.id


def test_field_names_goals_and_languages_are_not_likeness(client, db, make_user):
    a, b = _people(client, db, make_user, ["Coral reef ecology", "Byzantine coin hoards"], goals=["collaborator"],
                   languages=["en"], career_stage="postdoc")
    assert abs(api.similarity(db, a.id, b.id)) < 0.1


@pytest.mark.parametrize("bio", ["", "!!!", "🙂", "physics", "the of and"])
def test_empty_and_near_empty_profiles_never_match(client, db, make_user, bio):
    a, b = _people(client, db, make_user, [bio, bio], goals=["collaborator"], languages=["en"])
    assert get_fingerprint(db, a.id).vector is None
    assert api.similarity(db, a.id, b.id) == 0.0 and api.fingerprint_vector(db, a.id) is None
    assert service.suggestions(db, a.id) == []


def test_a_card_without_evidence_claims_nothing():
    a, b = Fingerprint(user_id="a"), Fingerprint(user_id="b")
    feats = ranking.features(a, b)
    assert feats["sim"] == 0.0
    line = ranking.why_line(a, b, feats, {"bio": "x"})
    assert line == ranking.NOTHING_SHARED and "imilar" not in line


def test_a_query_without_words_finds_nobody(client, db, make_user):
    me, _ = _people(client, db, make_user, [RUSSIAN[0][0], RUSSIAN[0][1]])
    for q in ("!!!", "🙂", "  ", "the"):
        assert api.search_people(db, q, viewer_id=me.id) == []
    assert textsim.nearest(db, [0.0] * 256, k=5, version=textsim.index_version()) == []


def test_shared_words_are_named_as_written_and_character_pairs_never(client, db, make_user):
    fr = PROFILES["French"]
    me, _twin = _people(client, db, make_user, fr[0])
    why = service.suggestions(db, me.id)[0]["why"]
    assert "génétique" in why and "genetique" not in why
    zh, _ = _people(client, db, make_user, CHINESE[0])
    assert get_fingerprint(db, zh.id).keywords == ["dna"]


def _stale(db, *users):
    for u in users:
        fp = get_fingerprint(db, u.id)
        fp.index_version = 5  # made before every script was covered: another kind of vector
        fp.vector = fp.public_vector = [1.0] + [0.0] * (len(fp.vector) - 1)
    db.commit()


def test_vectors_of_two_versions_are_never_compared(client, db, make_user):
    me, twin, other = _people(client, db, make_user, [*RUSSIAN[0], RUSSIAN[1][0]])
    _stale(db, twin, other)
    assert api.similarity(db, me.id, twin.id) == 0.0
    assert service.suggestions(db, me.id) == []
    assert api.search_people(db, RUSSIAN[0][1], viewer_id=me.id, exclude_user_ids=[me.id]) == []
    assert len(db_nearest(db, Fingerprint, Fingerprint.vector, [1.0] + [0.0] * 255, k=5)) == 3  # they are there
    assert api.reindex_stale(db) == {"reindexed": 2}
    assert api.reindex_stale(db) == {"reindexed": 0}
    assert service.suggestions(db, me.id)[0]["user_id"] == twin.id


def test_a_member_with_an_old_fingerprint_gets_a_new_one_when_they_look(client, db, make_user):
    me, twin = _people(client, db, make_user, RUSSIAN[0])
    _stale(db, me)
    assert service.suggestions(db, me.id)[0]["user_id"] == twin.id
    assert get_fingerprint(db, me.id).index_version == textsim.index_version()
    _stale(db, me)
    assert api.fingerprint_vector(db, me.id) != [1.0] + [0.0] * 255  # what the feed reads


def test_another_model_makes_every_fingerprint_stale(client, db, make_user, monkeypatch):
    me, twin = _people(client, db, make_user, RUSSIAN[0])

    class Model(embeddings.HashingEmbedder):
        model_name = "some/model"

    monkeypatch.setattr(embeddings, "_embedder", Model(256))
    assert get_fingerprint(db, me.id).index_version != textsim.index_version()
    assert api.reindex_stale(db) == {"reindexed": 2}
    assert api.similarity(db, me.id, twin.id) > 0.15


def test_one_failing_member_does_not_stop_the_rebuild(client, db, make_user, monkeypatch):
    me, twin = _people(client, db, make_user, RUSSIAN[0])
    _stale(db, me, twin)
    real = api._fp.refresh
    monkeypatch.setattr(api._fp, "refresh", lambda s, uid: 1 / 0 if uid == me.id else real(s, uid))
    api.reindex_stale(db)
    assert get_fingerprint(db, twin.id).index_version == textsim.index_version()
