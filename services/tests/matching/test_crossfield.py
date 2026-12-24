"""Places for people from another field (crossfield.py): one in five, only with similar work, in both rankers."""
from __future__ import annotations

import pytest

from agora.modules.matching import answers, crossfield, network, service
from agora.modules.matching.answers import MatchAnswersIn
from tests.matching.fixtures import PHYSICIST
from tests.matching.test_network_ranker import _member, _refresh, _work

A = "0000-0002-1825-0097"


def _place(picks: str, other: str, limit: int, blocked: str = "") -> str:
    return "".join(crossfield.place(list(picks), list(other), limit, lambda x: x in other, lambda x: x not in blocked))


def test_each_block_of_five_holds_somebody_from_another_field():
    assert _place("abcdefghij", "XY", 10) == "abcdXefghY"  # the last place of each block; the others move down
    assert _place("abXdefghij", "XY", 10) == "abXdefghiY"  # a block that has one is left alone
    assert _place("abcdefghiX", "XY", 10) == "abcdXefghY"  # somebody further down moves up; nobody twice
    assert _place("abcdefghij", "XY", 10, blocked="X") == "abcdYefghi"
    assert _place("abcdefghij", "", 10) == "abcdefghij"
    assert _place("abcd", "X", 10) == "abcdX" and _place("abc", "X", 10) == "abc"  # nobody left to order
    assert _place("abc", "X", 3) == "abc"  # too short a list for a kept place


@pytest.fixture(params=["classic", "network"])
def lab(request, db, make_user, world, monkeypatch):
    """Ana, seven people with exactly her field and words, one from another field with some of her words."""
    monkeypatch.setenv(network.MODE_ENV, request.param)
    monkeypatch.setenv(answers.QUESTIONS_ENV, "on")
    ana = _member(db, make_user, world, "Ana", PHYSICIST, [_work("p", A, "x1")], orcid=A)
    twins = [_member(db, make_user, world, f"Twin{i}", PHYSICIST) for i in range(7)]
    far = _member(db, make_user, world, "Far", {**PHYSICIST, "fields": ["Biology"], "methods": [], "topics": [],
                                                "bio": "Biologist imaging living cells with light-sheet microscopy."})
    odd = _member(db, make_user, world, "Odd", {"fields": ["Law"], "bio": "zoning", "languages": ["en"], "goals": []})
    _refresh(db, ana, *twins, far, odd)
    return ana, far, odd


def _ids(db, user):
    return [c["user_id"] for c in service.suggestions(db, user.id, limit=5)]


def test_the_last_of_five_places_goes_to_the_most_similar_person_from_another_field(db, lab, monkeypatch):
    ana, far, odd = lab
    got = _ids(db, ana)
    assert got[4] == far.id and len(set(got)) == 5 and odd.id not in got
    assert service.suggestions(db, ana.id, limit=5)[4]["cross_field"] is True
    assert service.ranked(db, ana.id, 5).order == got  # the notice about new people uses the same order
    monkeypatch.setenv(crossfield.CROSS_ENV, "bonus")
    assert _ids(db, ana)[4] != far.id


@pytest.mark.parametrize(("distance", "kept"), [(1, False), (2, False), (3, True), (4, True)])
def test_no_kept_place_for_a_member_who_wants_their_own_field(db, lab, distance, kept):
    ana, far, _ = lab
    answers.save(db, ana.id, MatchAnswersIn(distance=distance))
    assert (far.id in _ids(db, ana)) is kept
