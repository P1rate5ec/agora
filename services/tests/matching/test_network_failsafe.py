"""Audit P2-4 / P2-5 regression tests (built from /tmp/poc/test_net_failsafe.py and test_net_scoreleak.py).

P2-4: the network ranker is used only for a viewer with a known author identity; a candidate whose co-authorship
with the viewer cannot be ruled out is never put on the network shelf.
P2-5: a card's score and place never reveal shared co-authors of someone the viewer may see nothing of, and known
colleagues carry no distinctive score."""
from __future__ import annotations

import logging

import pytest

from agora.modules.matching import api, network, ranking, service
from tests.matching.fixtures import BIOLOGIST, ECONOMIST, PHYSICIST

A_ID, B_ID, E_ID, N_ID = "0000-0001-0000-000a", "0000-0001-0000-000b", "0000-0001-0000-000e", "0000-0001-0000-0001"


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv(network.MODE_ENV, "network")


def _work(title: str, *keys: str) -> dict:
    return {"title": title, "abstract": "", "doi": f"10.1/{title}", "topics": [], "coauthor_keys": list(keys),
            "unverified": False}


def _member(make_user, world, name: str, profile: dict, works: list[dict], **kw):
    u = make_user(name, **kw)
    world.profiles[u.id] = dict(profile)
    world.works[u.id] = works
    return u


def _refresh(db, *users) -> None:
    for u in users:
        api.refresh_fingerprint(db, u.id)
    db.commit()


def test_colleague_without_known_identity_is_not_shown_as_new_contact(db, make_user, world, on, caplog):
    """PoC: Ana and Ben co-wrote a paper; neither has a sign-in ORCID iD or a connected account. Before the fix Ben
    came back as a `periphery_contact` ("you share 4 co-authors"). Now Ana gets exactly the classic ranking."""
    joint = _work("joint", "ana-key", "ben-key", "x1", "x2")
    a = _member(make_user, world, "Ana", PHYSICIST, [joint])
    b = _member(make_user, world, "Ben", BIOLOGIST, [joint])
    _refresh(db, a, b)
    assert network.identity_keys(db, a.id, None) == set()
    before = network.FALLBACKS["no_identity"]
    with caplog.at_level(logging.INFO, logger="agora.matching"):
        cards = service.suggestions(db, a.id)
    assert all(c.get("shelf") != "periphery_contact" for c in cards)
    assert cards == service.classic_suggestions(db, a.id)
    assert network.FALLBACKS["no_identity"] == before + 1
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "fell back to classic" in logged and a.id not in logged and "Ana" not in logged


def test_integrations_not_answering_means_unknown_identity(db, make_user, world, on, monkeypatch):
    monkeypatch.setattr("agora.modules.matching.deps.own_author_keys", lambda db, uid: None)
    joint = _work("joint", A_ID, B_ID, "x1")
    a = _member(make_user, world, "Ana", PHYSICIST, [joint], orcid=A_ID)
    b = _member(make_user, world, "Ben", BIOLOGIST, [joint], orcid=B_ID)
    _refresh(db, a, b)
    assert service.suggestions(db, a.id) == service.classic_suggestions(db, a.id)


def test_candidate_whose_co_authorship_cannot_be_ruled_out_stays_off_the_network_shelf(db, make_user, world, on):
    """Ana is known (ORCID iD), but her record lists her as "ana-key". Ben has no known identity, so nothing can
    show he is not her co-author: he is ranked on text only. New (known, not in her record) is a network contact."""
    a = _member(make_user, world, "Ana", PHYSICIST, [_work("joint", "ana-key", "ben-key", "x1", "x2")], orcid=A_ID)
    ben = _member(make_user, world, "Ben", BIOLOGIST, [_work("joint", "ana-key", "ben-key", "x1", "x2")])
    new = _member(make_user, world, "New", ECONOMIST, [_work("p3", "new", "x1")], orcid=N_ID)
    _refresh(db, a, ben, new)
    shelves = {c["user_id"]: c["shelf"] for c in service.suggestions(db, a.id)}
    assert shelves == {new.id: "periphery_contact", ben.id: "same_shelf"}


def _scoreleak_world(db, make_user, world, eco_keys: tuple[str, ...]):
    a = _member(make_user, world, "Ana", PHYSICIST, [_work("p1", A_ID, "x1", "x2")], orcid=A_ID)
    eco = _member(make_user, world, "Eco", ECONOMIST, [_work("p2", "eco", *eco_keys)], orcid=E_ID)
    twins = [_member(make_user, world, f"Twin{i}", PHYSICIST, []) for i in range(3)]
    _refresh(db, a, eco, *twins)
    world.visible[eco.id] = {}  # the viewer may see nothing of Eco
    return a, eco


def _view(db, a, eco, limit: int = 4) -> list[tuple[bool, str, float]]:
    return [(c["user_id"] == eco.id, c["shelf"], c["score"]) for c in service.suggestions(db, a.id, limit=limit)]


def test_hidden_profile_score_and_slot_do_not_reveal_shared_co_authors(db, make_user, world, on):
    """PoC: Eco's label was masked to same_shelf, but the score (1.299 against -0.433 for every text peer) and the
    slot gave the shared co-authors away. Now score and place are the same with and without them."""
    a, eco = _scoreleak_world(db, make_user, world, ("x1", "x2"))
    shared = _view(db, a, eco)
    world.works[eco.id] = [_work("p2", "eco", "y1", "y2")]
    _refresh(db, eco)
    assert _view(db, a, eco) == shared
    e = next(s for is_eco, _, s in shared if is_eco)
    assert all(0.0 <= s <= 1.0 for _, _, s in shared) and not e > max(s for is_eco, _, s in shared if not is_eco)


def test_classic_ranking_also_ignores_co_authors_of_a_hidden_profile(db, make_user, world, monkeypatch):
    monkeypatch.delenv(network.MODE_ENV, raising=False)
    a, eco = _scoreleak_world(db, make_user, world, ("x1", "x2"))
    shared = [(c["user_id"] == eco.id, c["score"]) for c in service.suggestions(db, a.id, limit=4)]
    world.works[eco.id] = [_work("p2", "eco", "y1", "y2")]
    _refresh(db, eco)
    assert [(c["user_id"] == eco.id, c["score"]) for c in service.suggestions(db, a.id, limit=4)] == shared


def test_known_colleague_score_is_a_plain_text_score(db, make_user, world, on):
    joint = _work("joint", A_ID, B_ID, "x1", "x2")
    a = _member(make_user, world, "Ana", PHYSICIST, [joint], orcid=A_ID)
    ben = _member(make_user, world, "Ben", PHYSICIST, [joint], orcid=B_ID)
    _refresh(db, a, ben)
    card = service.suggestions(db, a.id)[0]
    assert card["shelf"] == "known_colleague"
    classic = service.classic_suggestions(db, a.id)[0]
    assert card["score"] == classic["score"] and card["score"] > 0.0


def test_scores_are_bucketed_text_similarity(db, make_user, world):
    assert ranking.display_score(0.4321) == 0.45 and ranking.display_score(-1.3) == 0.0
    assert ranking.display_score(1.299) == 1.0
    a = _member(make_user, world, "Ana", PHYSICIST, [])
    b = _member(make_user, world, "Ben", BIOLOGIST, [])
    _refresh(db, a, b)
    for hit in api.search_people(db, "light-sheet microscopy", viewer_id=a.id):
        assert hit["score"] == ranking.display_score(hit["score"])
    for c in service.suggestions(db, a.id):
        assert c["score"] == ranking.display_score(c["score"])
