"""The opt-out from being recognised by co-authors (recognition.py): no list, card, evidence line, stored row or
route may link the member to a shared publication record, in either direction, and rebuilds must not undo it."""
from __future__ import annotations

import pytest

from agora.modules.matching import (
    answers,
    api,
    coauthor_index,
    colleagues,
    evidence,
    mutual,
    network,
    recognition,
    service,
)
from agora.modules.matching.fingerprint import get_fingerprint
from agora.modules.matching.models import CoauthorKey, Fingerprint, Outcome, Recognition
from tests.conftest import auth
from tests.matching.fixtures import BIOLOGIST, ECONOMIST, PHYSICIST
from tests.matching.test_network_ranker import _member, _refresh, _work

A, O, W = "0000-0002-1825-0097", "0000-0001-5109-3700", "0000-0002-9079-593X"
LABELS = {"periphery_contact", "known_colleague"}


@pytest.fixture(params=["classic", "network", "network+index+mutual"])
def mode(request, monkeypatch):
    monkeypatch.setenv(recognition.RECOGNITION_ENV, "on")
    monkeypatch.setenv(evidence.EVIDENCE_ENV, "on")
    monkeypatch.setenv(answers.QUESTIONS_ENV, "on")
    monkeypatch.setenv(network.MODE_ENV, "classic" if request.param == "classic" else "network")
    monkeypatch.setenv(coauthor_index.READ_ENV, "on" if "index" in request.param else "off")
    if "index" in request.param:
        monkeypatch.setenv(mutual.MUTUAL_ENV, "on")
    return request.param


@pytest.fixture
def village(db, make_user, world):
    """Olu uses an account name nobody would know. Ana wrote p1 with Olu (each has the other's key); Wen shares two
    co-authors with Olu; Bo shares them too and has not opted out of anything."""
    ana = _member(db, make_user, world, "Ana", PHYSICIST, [_work("p1", A, O, "x1", "x2")], orcid=A)
    olu = _member(db, make_user, world, "Olu", BIOLOGIST, [_work("p1", A, O, "x1", "x2")], orcid=O)
    wen = _member(db, make_user, world, "Wen", ECONOMIST, [_work("p2", W, "x1", "x2")], orcid=W)
    bo = _member(db, make_user, world, "Bo", BIOLOGIST, [_work("p3", "bo", "x1", "x2")])
    _refresh(db, ana, olu, wen, bo)
    return ana, olu, wen, bo


def _everything_said(db, viewer) -> list[dict]:
    return [*service.suggestions(db, viewer.id, limit=50), *colleagues.cards(db, viewer.id, limit=50),
            *service.saved_list(db, viewer.id)]


def _claims(db, viewer, other=None) -> list[dict]:
    """Cards that link the viewer to a shared publication record."""
    return [c for c in _everything_said(db, viewer) if (other is None or c["user_id"] == other.id)
            and (c.get("shelf") in LABELS or "co-author" in str(c))]


def test_without_an_opt_out_the_current_rules_apply(db, village, mode):
    ana, olu, wen, _ = village
    assert _claims(db, wen, olu) and _claims(db, olu, wen)
    if mode != "classic":
        assert [c["user_id"] for c in colleagues.cards(db, ana.id)] == [olu.id]
        assert [c["user_id"] for c in colleagues.cards(db, olu.id)] == [ana.id]


def test_opted_out_member_is_never_linked_in_either_direction(db, village, mode):
    ana, olu, wen, bo = village
    service.save(db, wen.id, olu.id)  # the saved list has a why line too
    recognition.save(db, olu.id, False)
    for other in (ana, wen, bo):
        assert _claims(db, other, olu) == []
    assert _claims(db, olu) == []  # and Olu's own lists make no such claim about anyone
    assert olu.id in [c["user_id"] for c in service.suggestions(db, ana.id, limit=50)]  # an ordinary text match
    assert _claims(db, wen, bo)  # everybody else keeps the current rules


def test_opted_out_member_looks_like_a_stranger_with_the_same_text(db, village, mode, make_user, world):
    """Nothing about Olu's card or place differs from a member with the same text and no publication record."""
    ana, olu, *_ = village
    recognition.save(db, olu.id, False)
    twin = _member(db, make_user, world, "Twin", BIOLOGIST, [{**_work("p1"), "coauthor_keys": []}], orcid=None)
    _refresh(db, twin)
    cards = {c["user_id"]: c for c in service.suggestions(db, ana.id, limit=50)}
    drop = ("user_id", "display_name")
    assert {k: v for k, v in cards[olu.id].items() if k not in drop} == {
        k: v for k, v in cards[twin.id].items() if k not in drop}
    order = [uid for uid, c in cards.items() if c.get("shelf") not in LABELS]  # the shelf both are on
    assert abs(order.index(olu.id) - order.index(twin.id)) == 1


def test_rows_are_erased_and_no_rebuild_brings_them_back(db, village, mode):
    ana, olu, wen, _ = village
    service.record_outcome(db, wen.id, olu.id, "save")
    assert db.query(Outcome).one().features["coauthors"] > 0

    def stored():
        return (db.query(CoauthorKey).filter(CoauthorKey.user_id == olu.id).count(), get_fingerprint(db, olu.id).coauthors)

    assert stored()[0] > 0 and stored()[1]
    recognition.save(db, olu.id, False)
    assert stored() == (0, [])
    assert db.query(Outcome).one().features["coauthors"] == 0.0
    service.record_outcome(db, wen.id, olu.id, "save")
    assert all(o.features["coauthors"] == 0.0 for o in db.query(Outcome))
    _refresh(db, olu)
    assert stored() == (0, [])
    db.query(Fingerprint).update({"index_version": 0})
    api.reindex_stale(db)
    assert stored() == (0, [])
    db.query(CoauthorKey).delete()
    coauthor_index.rebuild(db)
    assert stored() == (0, []) and db.query(CoauthorKey).filter(CoauthorKey.user_id == ana.id).count() > 0


def test_a_leftover_co_author_list_is_never_used(db, village, mode):
    """Even if a fingerprint of an opted-out member still held co-authors, nothing reads them."""
    ana, olu, wen, bo = village
    recognition.save(db, olu.id, False)
    db.query(Fingerprint).filter(Fingerprint.user_id == olu.id).update({"coauthors": [A, "x1", "x2"]})
    for key in (A, "x1", "x2"):
        db.add(CoauthorKey(user_id=olu.id, key=key, norm=key))
    db.flush()
    assert all(_claims(db, other, olu) == [] for other in (ana, wen, bo)) and _claims(db, olu) == []
    assert service.pair_features(db, wen.id, olu.id)["coauthors"] == 0.0
    coauthor_index.rebuild(db)
    assert db.query(CoauthorKey).filter(CoauthorKey.user_id == olu.id).count() == 0


def test_changing_your_mind_restores_the_current_rules(db, village, mode):
    _, olu, wen, _ = village
    before = service.suggestions(db, wen.id, limit=50)
    recognition.save(db, olu.id, False)
    recognition.save(db, olu.id, True)
    assert service.suggestions(db, wen.id, limit=50) == before and _claims(db, wen, olu)


def test_route_is_personal_human_only_and_can_be_switched_off(client, db, village, monkeypatch, make_user):
    monkeypatch.setenv(recognition.RECOGNITION_ENV, "off")
    ana, olu, *_ = village
    url = "/v1/matching/recognition"
    assert client.get(url, headers=auth(olu)).json() == {"enabled": False}
    assert client.put(url, json={"recognised": False}, headers=auth(olu)).status_code == 404
    monkeypatch.delenv(recognition.RECOGNITION_ENV)  # offered by default
    assert client.get(url).status_code == 401
    assert client.get(url, headers=auth(olu)).json() == {"enabled": True, "recognised": True}
    assert client.put(url, json={}, headers=auth(olu)).status_code == 422
    assert client.put(url, json={"recognised": False}, headers=auth(olu)).json() == {"enabled": True, "recognised": False}
    assert client.get(url, headers=auth(ana)).json() == {"enabled": True, "recognised": True}  # only ever your own
    agent = make_user("Bot", is_agent=True)
    assert client.put(url, json={"recognised": False}, headers=auth(agent)).status_code == 403


def test_a_stored_opt_out_holds_when_the_switch_goes_off_and_can_be_undone(db, village, monkeypatch):
    _, olu, wen, _ = village
    monkeypatch.setenv(recognition.RECOGNITION_ENV, "on")
    recognition.save(db, olu.id, False)
    monkeypatch.setenv(recognition.RECOGNITION_ENV, "off")
    _refresh(db, olu)
    assert _claims(db, wen, olu) == []
    assert recognition.view(db, olu.id) == {"enabled": True, "recognised": False}
    recognition.save(db, olu.id, True)
    assert _claims(db, wen, olu) and recognition.view(db, olu.id) == {"enabled": False}


def test_export_api_and_deletion(db, village, monkeypatch):
    monkeypatch.setenv(recognition.RECOGNITION_ENV, "on")
    _, olu, *_ = village
    assert api.recognised_by_coauthors(db, olu.id) and api.export_user_data(db, olu.id)["recognised_by_coauthors"] is True
    recognition.save(db, olu.id, False)
    assert not api.recognised_by_coauthors(db, olu.id)
    assert api.export_user_data(db, olu.id)["recognised_by_coauthors"] is False
    api.delete_user_data(db, olu.id)
    assert db.query(Recognition).count() == 0


def test_the_first_fingerprint_after_an_early_opt_out_holds_no_co_authors(db, make_user, world, monkeypatch):
    monkeypatch.setenv(recognition.RECOGNITION_ENV, "on")
    u = _member(db, make_user, world, "Early", PHYSICIST, [_work("p", "me", "x1")])
    recognition.save(db, u.id, False)
    _refresh(db, u)
    assert get_fingerprint(db, u.id).coauthors == [] and db.query(CoauthorKey).count() == 0
