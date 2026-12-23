"""Importance per wish and the "how far from your field" answer (answers.py), with the same three-way choice."""
from __future__ import annotations

import pytest

from agora.modules.matching import answers, crossfield, evidence, missing, network, ranking, service
from agora.modules.matching.answers import Given, MatchAnswersIn
from agora.modules.matching.models import Fingerprint
from tests.conftest import auth
from tests.matching.fixtures import BIOLOGIST, ECONOMIST, PHYSICIST
from tests.matching.test_network_ranker import _member, _refresh


@pytest.fixture
def on(monkeypatch):
    for env in (answers.QUESTIONS_ENV, missing.MV_ENV, evidence.EVIDENCE_ENV):
        monkeypatch.setenv(env, "on")


def _put(client, u, **body):
    return client.put("/v1/matching/answers", json=body, headers=auth(u))


def test_defaults_change_nothing_and_are_private(client, make_user, on):
    out = client.get("/v1/matching/answers", headers=auth(make_user("Ana"))).json()
    assert out["distance"] == 3 and out["importance"] == {}
    assert out["levels"] == dict.fromkeys(("offers", "wants", "importance", "distance"), "matching")


def test_importance_follows_its_wish(client, db, make_user, on):
    u = make_user("Ana")
    out = _put(client, u, wants=["Flow  cytometry", "Grant advice"],
               importance={"flow cytometry": "high", "Not a wish": "low"}).json()
    assert out["importance"] == {"Flow cytometry": "high", "Grant advice": "normal"}
    assert _put(client, u, distance=5).json()["importance"] == out["importance"]  # only what was sent changes
    assert _put(client, u, wants=["Grant advice"]).json()["importance"] == {"Grant advice": "normal"}
    assert _put(client, u, wants=["Flow cytometry"]).json()["importance"] == {"Flow cytometry": "normal"}  # forgotten
    assert answers.export_for(db, u.id)["distance"] == 5


@pytest.mark.parametrize("body", [{"distance": 0}, {"distance": 6}, {"importance": {"x": "urgent"}},
                                  {"levels": {"distance": "public"}}])
def test_bad_values_are_refused(client, make_user, on, body):
    assert _put(client, make_user("Ana"), **body).status_code == 422


def test_off_means_not_used(db, make_user, on):
    u = make_user("Ana")
    answers.save(db, u.id, MatchAnswersIn(wants=["pcr"], importance={"pcr": "high"}, distance=5,
                                          levels={"importance": "off", "distance": "off"}))
    got = answers.given(db, [u.id])[u.id]
    assert got.wants == ("pcr",) and got.importance == {} and got.distance is None
    assert answers.distance_of(db, u.id) is None


def _fp(uid: str, *methods: str) -> Fingerprint:
    return Fingerprint(user_id=uid, methods=list(methods), needs=[], fields=[], topics=[], coauthors=[], keywords=[])


def test_a_wish_that_matters_a_lot_goes_first_and_one_that_matters_little_last():
    me, pool = _fp("me", "sql"), {"a": _fp("a", "pcr"), "b": _fp("b", "mass spectrometry"), "both": _fp("both", "gis")}
    tie = {"a": 0.3, "b": 0.2, "both": 0.1}
    theirs = {"both": Given(wants=("sql",))}

    def order(**importance):
        mine = Given(wants=("PCR", "Mass spectrometry", "GIS"), importance={k.replace("_", " "): v for k, v in importance.items()})
        return missing.shelf(me, pool, tie, {"me": mine, **theirs})

    assert order() == ["both", "a", "b"]
    assert order(mass_spectrometry="high") == ["b", "both", "a"]
    assert order(pcr="low") == ["both", "b", "a"]
    assert order(mass_spectrometry="high", gis="low")[0] == "b"


def _people(db, make_user, world):
    ana = _member(db, make_user, world, "Ana", PHYSICIST)
    near = _member(db, make_user, world, "Near", PHYSICIST)
    far = _member(db, make_user, world, "Far", {**PHYSICIST, "fields": ["Biology"]})  # same text otherwise
    other = _member(db, make_user, world, "Eco", ECONOMIST)
    _refresh(db, ana, near, far, other)
    return ana, near, far


@pytest.mark.parametrize("ranker", ["classic", "network"])
def test_distance_moves_only_the_members_own_list(db, make_user, world, on, monkeypatch, ranker):
    monkeypatch.setenv(network.MODE_ENV, ranker)
    ana, near, far = _people(db, make_user, world)

    def ids(viewer):
        return [c["user_id"] for c in service.suggestions(db, viewer.id)]

    def two():
        return [u for u in ids(ana) if u in (near.id, far.id)]

    default, others = ids(ana), (ids(near), ids(far))
    answers.save(db, ana.id, MatchAnswersIn(distance=1))
    assert two() == [near.id, far.id]
    answers.save(db, ana.id, MatchAnswersIn(distance=5))
    assert two() == [far.id, near.id] and (ids(near), ids(far)) == others
    answers.save(db, ana.id, MatchAnswersIn(distance=3))
    assert ids(ana) == default
    answers.save(db, ana.id, MatchAnswersIn(distance=1))
    monkeypatch.setenv(answers.QUESTIONS_ENV, "off")
    assert ids(ana) == default


def test_dial_sets_the_cross_field_weight_and_leaves_the_others(monkeypatch):
    w = dict(ranking.DEFAULT_WEIGHTS)
    got = {d: ranking.dialled(w, d)["cross"] for d in (None, 1, 2, 3, 4, 5)}
    assert got[None] == got[3] == 0.0  # other fields have places in the list instead of a bonus
    assert got[1] < got[2] < 0.0 < got[4] < got[5]
    assert all(ranking.dialled(w, d) == {**w, "cross": x} for d, x in got.items())
    monkeypatch.setenv(crossfield.CROSS_ENV, "bonus")  # the way it was
    assert ranking.dialled(w, None) is w and ranking.dialled(w, 3) is w
    assert ranking.dialled(w, 2)["cross"] == 0.0 and w == ranking.DEFAULT_WEIGHTS


def test_cards_name_them_only_at_level_shown(db, make_user, world, on):
    ana = _member(db, make_user, world, "Ana", PHYSICIST)
    sta = _member(db, make_user, world, "Sta", BIOLOGIST)
    _refresh(db, ana, sta)
    answers.save(db, ana.id, MatchAnswersIn(offers=["grant advice"]))

    def said():
        return [i["text"] for i in service.suggestions(db, ana.id)[0]["evidence"]]

    wish = "They asked about grant advice, which you work with"
    far = evidence.DISTANCE_TEXT[5]
    answers.save(db, sta.id, MatchAnswersIn(wants=["Grant advice"], importance={"Grant advice": "high"}, distance=5))
    assert not any("grant" in t or t == far for t in said())
    answers.save(db, sta.id, MatchAnswersIn(levels={"importance": "shown"}))
    assert not any("grant" in t or "matters" in t for t in said())  # never without the wish itself
    answers.save(db, sta.id, MatchAnswersIn(levels={"wants": "shown", "importance": "matching"}))
    assert wish in said()
    answers.save(db, sta.id, MatchAnswersIn(levels={"importance": "shown", "distance": "shown"}))
    assert wish + " (it matters a lot to them)" in said() and far in said()
