"""Adults-only for now (the founder 2026-12-12): AGORA_MIN_AGE, default 18, reversible. Members who passed the check as
13-17 under the earlier rule are held (paused, nothing deleted) and released when the minimum goes back below 18."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from agora.core import sideeffects
from agora.core.ids import utcnow
from agora.modules.account import agegate, agehold, api, lifecycle, membership, service
from agora.modules.account.models import AccountAgeHold, AccountAgeRefusal
from agora.modules.security import keycloak
from tests.conftest import auth

AGE = "/v1/account/confirm-age"
NOON = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


@pytest.fixture
def kc():
    fake = keycloak.FakeKeycloakAdmin(seed=False)
    keycloak.set_admin(fake)
    yield fake
    keycloak.set_admin(None)


def _run(db):
    return sideeffects.run_pending(db, due_before=utcnow() + timedelta(days=3650))


@pytest.mark.parametrize(("raw", "want"), [(None, 18), ("18", 18), ("13", 13), (" 13 ", 13), ("14", 18),
                                           ("16", 18), ("17", 18), ("12", 18), ("19", 18), ("0", 18), ("", 18),
                                           ("013", 18), ("13.0", 18), ("thirteen", 18)])
def test_min_age_setting_falls_back_to_18(monkeypatch, raw, want):
    if raw is None:
        monkeypatch.delenv("AGORA_MIN_AGE", raising=False)
    else:
        monkeypatch.setenv("AGORA_MIN_AGE", raw)
    assert agegate.min_age() == want
    assert agegate.younger_members_open() is (want < 18)


@pytest.fixture
def adults_only(monkeypatch):
    monkeypatch.delenv("AGORA_MIN_AGE", raising=False)  # the default


def test_one_day_before_the_18th_birthday_is_refused_without_a_cooldown(db, make_user, adults_only):
    """UTC decides; it may already be the birthday in the person's own time zone, so they can retry tomorrow."""
    u = make_user("Almost", adult_confirmed=False, status="pending", keycloak_sub="kc-almost")
    with pytest.raises(agegate.AgeCheckError) as e:
        agegate.confirm_age(db, u, date(2008, 12, 13), now=NOON)  # 17 years and 364 days in UTC
    assert (e.value.status, e.value.detail) == (403, agegate.REFUSED_DETAIL)
    assert not u.age_checked and not u.adult_confirmed and u.status == "pending"
    assert db.scalars(select(AccountAgeRefusal)).all() == []  # no cooldown marker
    late = datetime(2026, 12, 12, 23, 30, tzinfo=UTC)  # already the 13th east of UTC: still refused (UTC decides)
    with pytest.raises(agegate.AgeCheckError):
        agegate.confirm_age(db, u, date(2008, 12, 13), now=late)
    out = agegate.confirm_age(db, u, date(2008, 12, 13), now=NOON + timedelta(days=1))  # the next UTC day
    assert out == {"age_checked": True, "adult_confirmed": True}


def test_two_days_before_the_18th_birthday_is_refused_with_the_cooldown(db, make_user, adults_only):
    u = make_user("Almost2", adult_confirmed=False, status="pending", keycloak_sub="kc-almost2")
    with pytest.raises(agegate.AgeCheckError) as e:
        agegate.confirm_age(db, u, date(2008, 12, 14), now=NOON)
    assert (e.value.status, e.value.detail) == (403, agegate.REFUSED_DETAIL)
    assert db.scalars(select(AccountAgeRefusal)).all()  # the cooldown marker (keyed hashes only)
    with pytest.raises(agegate.AgeCheckError):
        agegate.confirm_age(db, u, date(2008, 12, 13), now=NOON + timedelta(days=1))  # cooldown still running


def test_the_18th_birthday_is_accepted_as_member_and_adult(db, make_user, adults_only):
    u = make_user("Today", adult_confirmed=False, status="pending")
    assert agegate.confirm_age(db, u, date(2008, 12, 12), now=NOON) == {"age_checked": True, "adult_confirmed": True}
    assert u.status == "active" and api.is_member(db, u.id) and api.is_adult(db, u.id)


def test_leap_day_birthday(db, make_user, adults_only):
    early = make_user("Leap1", adult_confirmed=False, keycloak_sub="kc-leap1")
    with pytest.raises(agegate.AgeCheckError):  # on 28 February 2026 a 29 February 2008 birthday is still 17
        agegate.confirm_age(db, early, date(2008, 2, 29), now=datetime(2026, 2, 28, 12, tzinfo=UTC))
    later = make_user("Leap2", adult_confirmed=False, keycloak_sub="kc-leap2")
    out = agegate.confirm_age(db, later, date(2008, 2, 29), now=datetime(2026, 3, 1, 12, tzinfo=UTC))
    assert out == {"age_checked": True, "adult_confirmed": True}


def test_a_refusal_cannot_be_retried_with_another_date_until_the_cooldown_ends(db, make_user, adults_only):
    u = make_user("Retry", adult_confirmed=False, keycloak_sub="kc-retry")
    with pytest.raises(agegate.AgeCheckError):
        agegate.confirm_age(db, u, date(2010, 5, 5), now=NOON)
    with pytest.raises(agegate.AgeCheckError) as e:
        agegate.confirm_age(db, u, date(1990, 5, 5), now=NOON + timedelta(hours=1))
    assert e.value.detail == agegate.REFUSED_DETAIL  # same neutral answer
    later = NOON + agegate.cooldown() + timedelta(minutes=1)
    assert agegate.confirm_age(db, u, date(1990, 5, 5), now=later)["adult_confirmed"] is True


def test_same_outcome_is_idempotent_and_a_different_one_is_409(client, db, make_user, adults_only):
    u = make_user("Once", adult_confirmed=False, status="pending")
    first = client.post(AGE, json={"birth_date": "1990-01-01"}, headers=auth(u))
    assert first.status_code == 200 and first.json() == {"age_checked": True, "adult_confirmed": True}
    again = client.post(AGE, json={"birth_date": "1985-06-06"}, headers=auth(u))
    assert again.status_code == 200 and again.json() == first.json()
    younger = date.today().replace(year=date.today().year - 15, day=1).isoformat()
    assert client.post(AGE, json={"birth_date": younger}, headers=auth(u)).status_code == 409
    db.refresh(u)
    assert u.age_checked and u.adult_confirmed


def test_minimum_13_still_admits_a_younger_member(db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    u = make_user("Teen", adult_confirmed=False, status="pending")
    assert agegate.confirm_age(db, u, date(2011, 1, 1), now=NOON) == {"age_checked": True, "adult_confirmed": False}


# ---- existing 13-17 accounts ----------------------------------------------------------------------------------------

def _teen(make_user, **kw):
    return make_user("Teen", adult_confirmed=False, age_checked=True, status="active", **kw)


def test_hold_pauses_a_younger_account_and_release_restores_it(client, db, make_user, monkeypatch, kc):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")  # first the open-from-13 world, then the minimum goes up to 18
    teen = _teen(make_user, keycloak_sub="kc-teen")
    adult = make_user("Adult", age_checked=True)
    membership.sync_role(db, teen.id)
    _run(db)
    assert kc.has_realm_role("kc-teen", membership.MEMBER_ROLE)

    monkeypatch.delenv("AGORA_MIN_AGE", raising=False)
    assert api.apply_age_holds(db) == {"min_age": 18, "held": 1, "released": 0}
    db.commit()
    db.refresh(teen)
    assert not teen.age_checked and teen.status == "pending" and agehold.is_held(db, teen.id)
    assert adult.age_checked and adult.status == "active" and not agehold.is_held(db, adult.id)
    _run(db)
    assert not kc.has_realm_role("kc-teen", membership.MEMBER_ROLE)  # no chat or feed sign-in
    me = client.get("/v1/account/me", headers=auth(teen))
    assert me.status_code == 200 and me.json()["age_hold"] is True and me.json()["age_checked"] is False
    assert client.get("/v1/account/privacy", headers=auth(teen)).status_code == 403  # every other route
    r = client.post(AGE, json={"birth_date": "1990-01-01"}, headers=auth(teen))
    assert r.status_code == 403 and r.json()["detail"] == agehold.HELD_DETAIL
    assert "age" not in agehold.HELD_DETAIL.lower() and "18" not in agehold.HELD_DETAIL
    assert api.apply_age_holds(db)["held"] == 0  # idempotent

    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    assert api.apply_age_holds(db) == {"min_age": 13, "held": 0, "released": 1}
    db.commit()
    db.refresh(teen)
    assert teen.age_checked and not teen.adult_confirmed and teen.status == "active"
    assert not agehold.is_held(db, teen.id)
    _run(db)
    assert kc.has_realm_role("kc-teen", membership.MEMBER_ROLE)
    assert client.get("/v1/account/me", headers=auth(teen)).json()["age_hold"] is False


def test_hold_keeps_banned_and_deactivated_status(db, make_user, adults_only):
    banned = _teen(make_user)
    banned.status = "banned"
    gone = _teen(make_user)
    lifecycle.deactivate(db, gone.id)
    db.commit()
    assert api.apply_age_holds(db)["held"] == 2
    assert banned.status == "banned" and gone.status == "deactivated"
    lifecycle.reactivate(db, gone.id)  # comes back paused, not active
    assert gone.status == "pending" and not gone.age_checked


def test_staff_reset_clears_the_hold_and_the_new_date_decides(db, make_user, adults_only):
    teen = _teen(make_user)
    agehold.apply(db)
    agegate.staff_reset(db, teen)
    assert not agehold.is_held(db, teen.id)
    assert agegate.confirm_age(db, teen, date(2008, 1, 1), now=NOON)["adult_confirmed"] is True  # turned 18 since
    assert teen.status == "active"


def test_account_deletion_drops_the_hold(db, make_user, adults_only):
    teen = _teen(make_user)
    agehold.apply(db)
    assert agehold.is_held(db, teen.id)
    service.delete_account(db, teen.id)
    assert db.scalars(select(AccountAgeHold).where(AccountAgeHold.user_id == teen.id)).first() is None


def test_the_hold_job_is_scheduled():
    assert "account.apply_age_holds" in {name for name, _fn, _every in api.PERIODIC_JOBS}


@pytest.mark.parametrize("between", ["14", "15", "16", "17"])
def test_a_minimum_between_13_and_18_keeps_holds_and_refuses_younger_members(db, make_user, monkeypatch, between):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    kid = make_user("Kid", status="pending", adult_confirmed=False, keycloak_sub="kc-kid-" + between)
    agegate.confirm_age(db, kid, date(2012, 6, 1), now=NOON)  # 14 under the open-from-13 rule
    monkeypatch.setenv("AGORA_MIN_AGE", "18")
    assert agehold.apply(db)["held"] == 1
    monkeypatch.setenv("AGORA_MIN_AGE", between)  # read as 18: nothing is released
    assert agehold.apply(db) == {"min_age": 18, "held": 0, "released": 0}
    db.refresh(kid)
    assert agehold.is_held(db, kid.id) and not kid.age_checked and kid.status == "pending"
    other = make_user("Other", status="pending", adult_confirmed=False, keycloak_sub="kc-other-" + between)
    with pytest.raises(agegate.AgeCheckError):
        agegate.confirm_age(db, other, date(2009, 6, 1), now=NOON)  # 17


def test_a_paused_account_deleted_cannot_sign_up_again_with_an_adult_date(db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    kid = make_user("Kid", status="pending", adult_confirmed=False, email="kid+x@example.org", keycloak_sub="kc-k1")
    agegate.confirm_age(db, kid, date(2011, 6, 1), now=NOON)
    monkeypatch.delenv("AGORA_MIN_AGE", raising=False)
    assert agehold.apply(db)["held"] == 1
    assert agegate._refusal(db, kid, utcnow()) is not None  # the pause leaves the refusal markers
    db.execute(AccountAgeRefusal.__table__.delete())  # as if they had expired while the account stayed paused
    db.flush()
    agehold.note_email_verified(db, kid.id, True)  # the member's own sign-in showed a verified e-mail
    service.delete_account(db, kid.id)
    db.commit()
    again = make_user("Kid again", status="pending", adult_confirmed=False, email="kid@example.org", keycloak_sub="kc-k2")
    with pytest.raises(agegate.AgeCheckError) as e:
        agegate.confirm_age(db, again, date(1990, 1, 1), email_verified=True)
    assert (e.value.status, e.value.detail) == (403, agegate.REFUSED_DETAIL)
    assert not again.age_checked
    later = utcnow() + agegate.cooldown() + timedelta(minutes=1)
    assert agegate.confirm_age(db, again, date(1990, 1, 1), now=later, email_verified=True)["adult_confirmed"] is True


def test_release_clears_the_markers_of_the_pause(db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    kid = make_user("Kid", status="pending", adult_confirmed=False, email="teen@example.org", keycloak_sub="kc-t1")
    agegate.confirm_age(db, kid, date(2011, 6, 1), now=NOON)
    monkeypatch.delenv("AGORA_MIN_AGE", raising=False)
    agehold.apply(db)
    assert db.scalars(select(AccountAgeRefusal)).all()
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    assert agehold.apply(db)["released"] == 1
    assert db.scalars(select(AccountAgeRefusal)).all() == []


def test_two_workers_holding_the_same_account_do_not_fail(db, make_user, adults_only, monkeypatch):
    teen = _teen(make_user)
    db.add(AccountAgeHold(user_id=teen.id, prior_status="active"))  # the other worker's row, not seen by is_held yet
    db.flush()
    monkeypatch.setattr(agehold, "is_held", lambda _db, _uid: False)
    assert agehold.hold(db, teen) is False
    db.commit()  # the session is still usable
    assert len(db.scalars(select(AccountAgeHold).where(AccountAgeHold.user_id == teen.id)).all()) == 1


def test_markers_written_twice_extend_one_row(db, make_user):
    u = make_user("Twice", email="twice@example.org", keycloak_sub="kc-twice")
    agegate.write_markers(db, u, NOON, email_verified=True)
    agegate.write_markers(db, u, NOON + timedelta(days=1), email_verified=True)
    rows = db.scalars(select(AccountAgeRefusal)).all()
    assert len(rows) == 2 and all(agegate._aware(r.expires_at) == NOON + timedelta(days=1) + agegate.cooldown()
                                  for r in rows)
