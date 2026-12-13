"""Age-check cooldown markers: the e-mail marker is written and honoured only for an e-mail the sign-in token says is
verified, and markers written by a hold (or by deleting a held account) are cleared when the minimum goes back to 13,
while genuine refusal markers stay."""
from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from agora.modules.account import agegate, agehold, service
from agora.modules.account.models import AccountAgeRefusal

NOON = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
KID = date(2016, 6, 1)  # 10
ADULT = date(1990, 1, 1)


def _markers(db) -> list[AccountAgeRefusal]:
    return list(db.scalars(select(AccountAgeRefusal)))


def _kid(make_user, n: str, email: str):
    return make_user(f"Kid {n}", email=email, keycloak_sub=f"kc-{n}", adult_confirmed=False, status="pending")


def test_an_unverified_email_gets_no_email_marker(db, make_user):
    kid = _kid(make_user, "u1", "victim@example.org")
    with pytest.raises(agegate.AgeCheckError):
        agegate.confirm_age(db, kid, KID, now=NOON, email_verified=False)
    assert len(_markers(db)) == 1  # the sign-in subject only
    owner = _kid(make_user, "u2", "victim@example.org")  # the real owner of the address signs up
    assert agegate.confirm_age(db, owner, ADULT, now=NOON, email_verified=True)["adult_confirmed"] is True


def test_an_email_marker_is_not_honoured_for_an_unverified_email(db, make_user):
    kid = _kid(make_user, "v1", "kid@example.org")
    with pytest.raises(agegate.AgeCheckError):
        agegate.confirm_age(db, kid, KID, now=NOON, email_verified=True)
    assert len(_markers(db)) == 2
    unverified = _kid(make_user, "v2", "kid@example.org")
    assert agegate.confirm_age(db, unverified, ADULT, now=NOON, email_verified=False)["adult_confirmed"] is True
    verified = _kid(make_user, "v3", "kid@example.org")
    with pytest.raises(agegate.AgeCheckError):
        agegate.confirm_age(db, verified, ADULT, now=NOON, email_verified=True)


def test_the_route_reads_the_email_verified_flag_of_the_sign_in(client, db, make_user):
    kid = _kid(make_user, "r1", "routekid@example.org")
    r = client.post("/v1/account/confirm-age", json={"birth_date": str(KID)},
                    headers={"Authorization": f"Bearer dev:{kid.id}::ev=0"})
    assert r.status_code == 403
    assert len(_markers(db)) == 1
    kid2 = _kid(make_user, "r2", "routekid2@example.org")
    r = client.post("/v1/account/confirm-age", json={"birth_date": str(KID)},
                    headers={"Authorization": f"Bearer dev:{kid2.id}"})
    assert r.status_code == 403
    assert len(_markers(db)) == 3


@pytest.mark.parametrize("claim,want", [(True, True), (False, False), ("true", False), (None, False)])
def test_token_email_verified_trusts_only_a_true_claim(monkeypatch, claim, want):
    from agora.core import auth

    monkeypatch.setattr(auth, "decode_token", lambda _t: {} if claim is None else {"email_verified": claim})
    assert agegate.token_email_verified("Bearer a.b.c") is want
    assert agegate.token_email_verified(None) is False


def test_token_email_verified_is_false_when_the_token_cannot_be_read(monkeypatch):
    from agora.core import auth

    def boom(_t):
        raise ValueError("bad token")

    monkeypatch.setattr(auth, "decode_token", boom)
    assert agegate.token_email_verified("Bearer a.b.c") is False


def _held(db, make_user, monkeypatch, n: str, email: str):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    teen = make_user(f"Teen {n}", email=email, keycloak_sub=f"kc-{n}", adult_confirmed=False, status="pending")
    agegate.confirm_age(db, teen, date(2011, 6, 1), now=NOON, email_verified=True)  # 15, checked at minimum 13
    monkeypatch.delenv("AGORA_MIN_AGE", raising=False)
    assert agehold.hold(db, teen)
    return teen


def test_minimum_back_to_13_clears_hold_markers_but_not_refusals(db, make_user, monkeypatch):
    kept = _held(db, make_user, monkeypatch, "h1", "held1@example.org")
    gone = _held(db, make_user, monkeypatch, "h2", "held2@example.org")
    assert {m.origin for m in _markers(db)} == {"hold"}
    agehold.note_email_verified(db, gone.id, True)
    service.delete_account(db, gone.id)
    db.commit()
    # each held subject has its hold marker; the deletion adds the verified e-mail's marker
    assert sorted(m.origin for m in _markers(db)) == ["held_deletion", "hold", "hold"]
    child = _kid(make_user, "c1", "child@example.org")
    with pytest.raises(agegate.AgeCheckError):
        agegate.confirm_age(db, child, KID, now=NOON, email_verified=True)
    refusals = {m.subject_hash for m in _markers(db) if m.origin == "refusal"}
    assert len(refusals) == 2
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    assert agehold.apply(db)["released"] == 1
    db.refresh(kept)
    assert kept.age_checked
    assert {m.subject_hash for m in _markers(db)} == refusals  # genuine refusals stay


def test_a_refusal_on_a_hold_marker_makes_it_a_refusal_marker(db, make_user, monkeypatch):
    teen = _held(db, make_user, monkeypatch, "h3", "held3@example.org")
    agegate.write_markers(db, teen, NOON)  # e.g. the same sign-in later refused at the check
    assert [m.origin for m in _markers(db)] == ["refusal"]
    assert agegate.clear_hold_markers(db) == 0


def test_a_held_account_deleted_without_a_verified_email_leaves_only_the_subject_marker(client, db, make_user,
                                                                                        monkeypatch):
    teen = _held(db, make_user, monkeypatch, "h4", "held4@example.org")
    db.commit()
    db.execute(AccountAgeRefusal.__table__.delete())
    db.commit()
    r = client.delete("/v1/account/me?now=true", headers={"Authorization": f"Bearer dev:{teen.id}::ev=0"})
    assert r.status_code == 200, r.text
    db.expire_all()
    from agora.core import sideeffects

    sideeffects.drain(db)
    db.commit()
    assert [m.origin for m in _markers(db)] == ["held_deletion"]  # the subject marker only
