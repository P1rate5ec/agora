"""The minimum age (AGORA_MIN_AGE, default 18) in core.auth: while it is 18, only a birth-date check passed as an adult
(`adult_confirmed`) counts; a check passed as 13-17 (`age_checked` alone) counts only once the minimum is lowered."""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from agora.core.auth import Principal, age_passed, minimum_age, require_member_human
from tests.conftest import auth


def _member_gate(db, user) -> int | None:
    """None when require_member_human lets the user through, else the HTTP status it refuses with."""
    try:
        require_member_human(Principal(user_id=user.id, roles=[], is_agent=False), db)
    except HTTPException as e:
        return e.status_code
    return None


@pytest.fixture
def younger(make_user):
    return make_user("Younger", age_checked=True, adult_confirmed=False)


def test_default_minimum_is_18(monkeypatch):
    monkeypatch.delenv("AGORA_MIN_AGE", raising=False)
    assert minimum_age() == 18


@pytest.mark.parametrize("value", ["", "abc", "12", "14", "15", "16", "17", "19", "0", "-3", "13.5", "None"])
def test_garbage_or_out_of_range_value_means_18(monkeypatch, value):
    monkeypatch.setenv("AGORA_MIN_AGE", value)
    assert minimum_age() == 18


@pytest.mark.parametrize("value,expected", [("13", 13), ("18", 18), (" 13 ", 13), (" 18", 18)])
def test_valid_values_are_read(monkeypatch, value, expected):
    monkeypatch.setenv("AGORA_MIN_AGE", value)
    assert minimum_age() == expected


def test_default_refuses_an_age_checked_only_user_and_passes_an_adult(monkeypatch, db, make_user, younger):
    monkeypatch.delenv("AGORA_MIN_AGE", raising=False)
    adult = make_user("Adult")
    assert not age_passed(younger)
    assert _member_gate(db, younger) == 403
    assert age_passed(adult)
    assert _member_gate(db, adult) is None


def test_default_refuses_the_agent_of_an_age_checked_only_owner(monkeypatch, client, db, make_user, younger):
    monkeypatch.delenv("AGORA_MIN_AGE", raising=False)
    bot = make_user("Bot", is_agent=True, owner_user_id=younger.id)
    assert client.get("/v1/notifications", headers=auth(bot)).status_code == 403
    adult_bot = make_user("Adult bot", is_agent=True, owner_user_id=make_user("Adult owner").id)
    assert client.get("/v1/notifications", headers=auth(adult_bot)).status_code == 200


def test_unchecked_user_is_refused_at_any_minimum(monkeypatch, db, make_user):
    unchecked = make_user("Unchecked", age_checked=False, adult_confirmed=False)
    for value in ("13", "18"):
        monkeypatch.setenv("AGORA_MIN_AGE", value)
        assert _member_gate(db, unchecked) == 403


def test_garbage_value_behaves_as_18(monkeypatch, db, younger):
    monkeypatch.setenv("AGORA_MIN_AGE", "not-a-number")
    assert _member_gate(db, younger) == 403


def test_minimum_13_lets_an_age_checked_only_user_and_their_agent_through(monkeypatch, client, db, make_user, younger):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    assert age_passed(younger)
    assert _member_gate(db, younger) is None
    bot = make_user("Bot", is_agent=True, owner_user_id=younger.id)
    assert client.get("/v1/notifications", headers=auth(bot)).status_code == 200
