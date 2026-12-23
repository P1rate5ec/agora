"""Postgres races at the door: one code for two people, the last place, and one person pressing twice."""
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import func, select

from agora.core.models import User
from agora.modules.account import admission, agegate
from agora.modules.account.models import AccountAdmission
from agora.modules.waitlist import invites
from agora.modules.waitlist.models import WaitlistInvite

from .test_account_concurrency import N, _race, pytestmark  # noqa: F401

DOB = date(1990, 1, 1)


def _people(db, n: int) -> list[str]:
    users = [User(display_name=f"P{i}", adult_confirmed=False, status="pending") for i in range(n)]
    db.add_all(users)
    db.commit()
    return [u.id for u in users]


def _join(s, uid: str, code: str | None) -> str:
    try:
        agegate.confirm_age(s, s.get(User, uid), DOB, entry=admission.Entry(code))
        return "in"
    except agegate.AgeCheckError as exc:
        return exc.code or "refused"


@pytest.mark.parametrize("_round", range(3))
def test_one_code_admits_one_person(db, monkeypatch, _round):
    monkeypatch.setenv("AGORA_ADMISSION_MODE", "invite")
    ids, code = _people(db, N), invites.make_link(db, "staff")["code"]
    db.commit()
    out = _race(lambda s, i: _join(s, ids[i], code))
    assert sorted(out) == ["in"] + ["invite_invalid"] * (N - 1)
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(User).where(User.age_checked)) == 1


@pytest.mark.parametrize("mode", ["open", "invite"])
def test_the_last_place_goes_to_one_person(db, monkeypatch, mode):
    monkeypatch.setenv("AGORA_ADMISSION_MODE", mode)
    monkeypatch.setenv("AGORA_MEMBER_LIMIT", "2")
    db.add(User(display_name="Here already", adult_confirmed=True))
    ids, codes = _people(db, N), [invites.make_link(db, "staff")["code"] for _ in range(N)]
    db.commit()
    out = _race(lambda s, i: _join(s, ids[i], codes[i]))
    assert sorted(out) == ["full"] * (N - 1) + ["in"]
    db.expire_all()
    assert admission.member_count(db) == 2
    assert db.scalar(select(func.count()).select_from(WaitlistInvite).where(WaitlistInvite.used_at.is_not(None))) == (mode == "invite")


def test_one_person_pressing_twice_uses_one_code_and_is_told_yes(db, monkeypatch):
    monkeypatch.setenv("AGORA_ADMISSION_MODE", "invite")
    (uid,), code = _people(db, 1), invites.make_link(db, "staff")["code"]
    db.commit()
    assert _race(lambda s, i: _join(s, uid, code)) == ["in"] * N
    assert db.scalar(select(func.count()).select_from(AccountAdmission)) == 1
