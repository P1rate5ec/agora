"""The two matching questions (answers.py) and their three-way privacy choice, with the shelf and the card evidence."""
from __future__ import annotations

import pytest

from agora.modules.matching import answers, api, evidence, missing, network, service
from agora.modules.matching.models import Answers
from tests.conftest import auth
from tests.matching.fixtures import BIOLOGIST, PHYSICIST
from tests.matching.test_network_ranker import _member, _refresh


@pytest.fixture
def on(monkeypatch):
    for env in (answers.QUESTIONS_ENV, missing.MV_ENV, evidence.EVIDENCE_ENV):
        monkeypatch.setenv(env, "on")
    monkeypatch.setenv(network.MODE_ENV, "network")


def _pair(db, make_user, world):
    """Ana wants flow cytometry time (an answer, on no profile); Sta offers it (an answer too)."""
    ana = _member(db, make_user, world, "Ana", PHYSICIST)
    sta = _member(db, make_user, world, "Sta", BIOLOGIST)
    fill = [_member(db, make_user, world, f"F{i}", PHYSICIST) for i in range(5)]
    world.matchable = None
    _refresh(db, ana, sta, *fill)
    answers.save(db, ana.id, answers.MatchAnswersIn(wants=["Flow cytometry time"]))
    answers.save(db, sta.id, answers.MatchAnswersIn(offers=["flow cytometry"]))
    return ana, sta


def _card(db, viewer, other):
    return next(c for c in service.suggestions(db, viewer.id, limit=5) if c["user_id"] == other.id)


def test_switched_off_nothing_is_asked_saved_or_read(client, db, make_user, monkeypatch):
    monkeypatch.delenv(answers.QUESTIONS_ENV, raising=False)
    u = make_user("Ana")
    assert client.get("/v1/matching/answers", headers=auth(u)).json() == {"enabled": False}
    assert client.put("/v1/matching/answers", json={"offers": ["x"]}, headers=auth(u)).status_code == 404
    db.add(Answers(user_id=u.id, offers=["x"], wants=[], levels={}))
    db.flush()
    assert answers.given(db, [u.id]) == {}


def test_answers_are_cleaned_limited_and_private_by_default(client, db, make_user, on):
    u, other = make_user("Ana"), make_user("Bo")
    body = {"offers": ["  Flow   cytometry ", "flow cytometry", "x" * 200, *[f"o{i}" for i in range(20)]],
            "levels": {"wants": "shown"}}
    out = client.put("/v1/matching/answers", json=body, headers=auth(u)).json()
    assert out["offers"][0] == "Flow cytometry" and len(out["offers"][1]) == answers.MAX_LEN
    assert len(out["offers"]) == answers.MAX_ITEMS and out["levels"] == {
        "offers": "matching", "wants": "shown", "importance": "matching", "distance": "matching"}
    assert client.put("/v1/matching/answers", json={"levels": {"offers": "public"}}, headers=auth(u)).status_code == 422
    assert client.put("/v1/matching/answers", json={"levels": {"bio": "off"}}, headers=auth(u)).status_code == 422
    assert client.get("/v1/matching/answers", headers=auth(u)).json()["offers"] == out["offers"]
    assert client.get("/v1/matching/answers", headers=auth(other)).json()["offers"] == []  # only ever your own
    assert client.get("/v1/matching/answers").status_code == 401


def test_refused_text_is_not_saved(db, make_user, on, monkeypatch):
    from fastapi import HTTPException

    from agora.modules.moderation import api as moderation

    u = make_user("Ana")
    monkeypatch.setattr(moderation, "check_text", lambda text: (False, ["not allowed"]))
    with pytest.raises(HTTPException):
        answers.save(db, u.id, answers.MatchAnswersIn(offers=["something"]))
    assert answers.export_for(db, u.id) is None


def test_matching_only_answer_puts_them_on_the_shelf_and_is_never_named(db, make_user, world, on):
    ana, sta = _pair(db, make_user, world)
    card = _card(db, ana, sta)
    assert card["shelf"] == "missing_volume"
    assert "cytometry" not in str(card).lower()  # level `matching`: used, named nowhere
    assert "cytometry" not in str(_card(db, sta, ana)).lower()  # nor Ana's wish on Sta's card


def test_shown_answers_are_named_on_the_card_and_off_answers_are_not_used(db, make_user, world, on):
    ana, sta = _pair(db, make_user, world)
    answers.save(db, sta.id, answers.MatchAnswersIn(levels={"offers": "shown"}))
    items = _card(db, ana, sta)["evidence"]
    assert {"kind": "offers", "text": "They work with flow cytometry, which you asked about"} in items
    assert all(i["kind"] != "wants" for i in _card(db, sta, ana)["evidence"])  # Ana's wish is still matching only
    answers.save(db, ana.id, answers.MatchAnswersIn(levels={"wants": "shown"}))
    assert {"kind": "wants", "text": "They asked about flow cytometry, which you work with"} in _card(db, sta, ana)["evidence"]
    answers.save(db, sta.id, answers.MatchAnswersIn(levels={"offers": "off"}))
    cards = service.suggestions(db, ana.id, limit=5)
    assert all(c["shelf"] != "missing_volume" and "cytometry" not in str(c).lower() for c in cards)


def test_shelf_ignores_answers_when_the_questions_are_switched_off(db, make_user, world, on, monkeypatch):
    ana, _ = _pair(db, make_user, world)
    monkeypatch.setenv(answers.QUESTIONS_ENV, "off")
    assert all(c["shelf"] != "missing_volume" for c in service.suggestions(db, ana.id, limit=5))


def test_answers_are_exported_and_deleted_with_the_member(db, make_user, world, on):
    ana, _ = _pair(db, make_user, world)
    assert api.export_user_data(db, ana.id)["answers"] == {
        "offers": [], "wants": ["Flow cytometry time"], "importance": {"Flow cytometry time": "normal"},
        "distance": None, "levels": dict.fromkeys(("offers", "wants", "importance", "distance"), "matching")}
    api.delete_user_data(db, ana.id)
    assert answers.export_for(db, ana.id) is None


def test_shelf_changes_no_list_when_nobody_has_a_need(db, make_user, world, on, monkeypatch):
    ana = _member(db, make_user, world, "Ana", PHYSICIST)
    others = [_member(db, make_user, world, f"F{i}", PHYSICIST if i % 2 else BIOLOGIST) for i in range(6)]
    world.matchable = None
    _refresh(db, ana, *others)
    with_shelf = [(c["user_id"], c["shelf"]) for c in service.suggestions(db, ana.id, limit=5)]
    monkeypatch.setenv(missing.MV_ENV, "off")
    assert with_shelf == [(c["user_id"], c["shelf"]) for c in service.suggestions(db, ana.id, limit=5)]
