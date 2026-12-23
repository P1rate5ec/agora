"""Conflict checks in Settle It, escrow, blind validation and publishing still see a shared co-author, but do not say
so about a member who turned "recognised by co-authors" off. A record that cannot be read counts as a conflict too."""
from __future__ import annotations

import pytest

from agora.modules.matching import recognition
from agora.modules.settleit import api as settleit


def _settleit(db, cand, party, third):
    return settleit.conflict_reasons(db, cand.id, party.id, third.id)


def _escrow(db, cand, party, third):
    from agora.modules.escrow import api

    did = api.create_deal(db, party.id, third.id, "d", [{"amount_minor": 100}])["id"]
    return api.arbiter_conflicts(db, did, cand.id)


def _blind(db, cand, party, _third):
    from agora.modules.blindvalidation import api

    return api.lab_conflicts(db, party.id, cand.id)


def _publishing(db, cand, party, third):
    from agora.modules.publishing.review import conflict_reason

    r = conflict_reason(db, cand.id, {party.id, third.id})
    return [r] if r else []


@pytest.fixture(autouse=True)
def _choice_offered(monkeypatch):
    monkeypatch.setenv(recognition.RECOGNITION_ENV, "on")


CALLERS = [_settleit, _escrow, _blind, _publishing]


@pytest.fixture
def people(db, make_user, monkeypatch):
    from agora.modules.integrations import api as integrations

    cand, party, third = make_user(), make_user(), make_user()
    monkeypatch.setattr(integrations, "coauthor_keys", lambda db, u: {"k"} if u in (cand.id, party.id) else {"z"})
    return cand, party, third


@pytest.mark.parametrize("caller", CALLERS, ids=lambda f: f.__name__)
def test_a_tie_is_named_when_both_allow_it(db, people, caller):
    (reason,) = caller(db, *people)
    assert reason.startswith("shares co-authors with ")


@pytest.mark.parametrize("who", [0, 1], ids=["candidate", "party"])
@pytest.mark.parametrize("caller", CALLERS, ids=lambda f: f.__name__)
def test_an_opted_out_member_still_conflicts_with_a_neutral_reason(db, people, caller, who):
    recognition.save(db, people[who].id, False)
    (reason,) = caller(db, *people)
    assert "co-author" not in reason and reason.startswith("could not be confirmed")


@pytest.mark.parametrize("caller", CALLERS, ids=lambda f: f.__name__)
@pytest.mark.parametrize("broken", ["record", "choice"])
def test_cannot_check_is_a_conflict(db, people, caller, broken, monkeypatch):
    from agora.modules.integrations import api as integrations
    from agora.modules.matching import api as matching

    def boom(*_a):
        raise RuntimeError("down")

    monkeypatch.setattr(*((integrations, "coauthor_keys", boom) if broken == "record"
                          else (matching, "recognised_by_coauthors", boom)))
    reasons = caller(db, *people)
    assert reasons and all(r.startswith("could not be confirmed") for r in reasons)


@pytest.mark.parametrize("caller", CALLERS, ids=lambda f: f.__name__)
def test_no_shared_co_author_no_reason(db, make_user, caller, monkeypatch):
    from agora.modules.integrations import api as integrations

    cand, party, third = make_user(), make_user(), make_user()
    recognition.save(db, cand.id, False)
    monkeypatch.setattr(integrations, "coauthor_keys", lambda db, u: {u})
    assert caller(db, cand, party, third) == []
