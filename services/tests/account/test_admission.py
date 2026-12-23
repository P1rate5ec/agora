"""Who may become a member: invite-only, open, paused, the member limit, and the record of accepted terms."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from agora.core.config import get_settings
from agora.core.ids import utcnow
from agora.modules.account import admission, agegate, agehold, erasure, terms
from agora.modules.account.models import AccountAdmission, AccountTermsAcceptance
from agora.modules.tripwire import switches
from agora.modules.waitlist import invites
from agora.modules.waitlist.models import WaitlistInvite
from tests.conftest import auth

AGE = "/v1/account/confirm-age"
DOB = "1990-01-01"


@pytest.fixture
def invite_only(monkeypatch):
    monkeypatch.setenv("AGORA_ADMISSION_MODE", "invite")


def _new(make_user, name="New", **kw):
    kw = {"adult_confirmed": False, "zulip_user_id": None, "mastodon_account_id": None, "status": "pending", **kw}
    return make_user(name, **kw)


def _code(db, **kw) -> str:
    out = invites.make_link(db, "staff", **kw)
    db.commit()
    return out["code"]


def _join(client, user, roles="", **body):
    return client.post(AGE, json={"birth_date": DOB, **body}, headers=auth(user, roles))


def test_defaults_are_invite_only_in_production_and_open_in_dev(monkeypatch):
    monkeypatch.delenv("AGORA_ADMISSION_MODE", raising=False)
    assert admission.configured_mode() == "open"
    monkeypatch.setattr(get_settings(), "env", "production")
    assert admission.configured_mode() == "invite" and terms.required()
    monkeypatch.setenv("AGORA_ADMISSION_MODE", "opne")  # a typo can only make it stricter
    assert admission.configured_mode() == "invite" and "AGORA_ADMISSION_MODE" in admission.problems()[0]
    monkeypatch.setenv("AGORA_ADMISSION_MODE", "open")
    assert admission.configured_mode() == "open" and admission.problems() == []


def test_uninvited_person_is_not_admitted_and_reaches_nothing(client, db, make_user, invite_only):
    u = _new(make_user)
    r = _join(client, u)
    assert r.status_code == 403 and r.json()["code"] == "invite_required"
    db.refresh(u)
    assert not u.age_checked and not u.adult_confirmed and u.status == "pending"
    assert client.get("/v1/groups", headers=auth(u)).status_code == 403
    me = client.get("/v1/account/me", headers=auth(u)).json()
    assert me["admission"] == {"admitted": False, "state": "invite_only"}
    assert client.delete("/v1/account/me", headers=auth(u)).status_code == 200  # may still take their account away


def test_a_code_admits_one_person_once(client, db, make_user, invite_only):
    a, b, code = _new(make_user, "A"), _new(make_user, "B"), _code(db)
    assert _join(client, a, invite_code=code).status_code == 200
    assert client.get("/v1/groups", headers=auth(a)).status_code == 200
    assert _join(client, b, invite_code=code).json()["code"] == "invite_invalid"
    assert _join(client, a, invite_code=code).status_code == 200  # the same member again: same answer, nothing used
    db.expire_all()
    inv = db.scalar(select(WaitlistInvite))
    assert inv.used_by == a.id and inv.used_at is not None
    assert code not in str(inv.__dict__) and invites.normalise_code(code) not in str(inv.__dict__)  # hash only
    assert db.scalar(select(AccountAdmission.via).where(AccountAdmission.user_id == a.id)) == "invite"
    assert client.get("/v1/account/me", headers=auth(a)).json()["admission"]["admitted"] is True


def test_wrong_used_revoked_and_expired_codes_get_one_answer(client, db, make_user, invite_only, monkeypatch):
    monkeypatch.setenv("AGORA_WAITLIST_INVITE_TRIES_PER_MINUTE", "0")
    used, revoked, expired = _code(db), _code(db), _code(db, now=utcnow() - timedelta(days=30))
    assert _join(client, _new(make_user), invite_code=used).status_code == 200
    row = db.scalar(select(WaitlistInvite).where(WaitlistInvite.code_hash == invites.code_hash(revoked)))
    invites.revoke(db, row.id)
    db.commit()
    u = _new(make_user)
    answers = {(r.status_code, r.text) for r in (_join(client, u, invite_code=c)
                                                 for c in (invites.new_code(), used, revoked, expired, "nonsense", "é" * 150))}
    assert len(answers) == 1 and answers.pop()[0] == 403
    checks = {client.post("/v1/waitlist/invites/check", json={"code": c}).text for c in (invites.new_code(), used, revoked, expired)}
    assert checks == {'{"status":"invalid"}'}


def test_a_refused_birth_date_does_not_use_up_the_invite(client, db, make_user, invite_only):
    code = _code(db)
    r = client.post(AGE, json={"birth_date": f"{date.today().year - 10}-01-01", "invite_code": code}, headers=auth(_new(make_user)))
    assert r.status_code == 403 and "code" not in r.json() and r.json()["detail"] == agegate.REFUSED_DETAIL
    assert _join(client, _new(make_user), invite_code=code).status_code == 200


def test_code_tries_are_rate_limited_per_account(client, db, make_user, invite_only):
    u = _new(make_user)
    codes = [_join(client, u, invite_code=invites.new_code()).status_code for _ in range(8)]
    assert codes[:6] == [403] * 6 and codes[6:] == [429, 429]


def test_code_is_not_bound_to_the_invited_address_and_can_be_typed(client, db, make_user, invite_only):
    code = _code(db)
    typed = " " + code.lower().replace("-", " ") + " "
    assert _join(client, _new(make_user, email="someone@other-university.example"), invite_code=typed).status_code == 200
    assert invites.normalise_code(invites.invite_url(code)) == invites.normalise_code(code)  # the whole link pasted
    assert invites.normalise_code("AGORA-OIL00-00000-00000-00000") == "01100" + "0" * 15


def test_pause_by_setting_and_by_staff_switch(client, db, make_user, monkeypatch):
    member = make_user("Member")
    monkeypatch.setenv("AGORA_ADMISSION_MODE", "paused")
    assert _join(client, _new(make_user)).json()["code"] == "paused"
    monkeypatch.setenv("AGORA_ADMISSION_MODE", "open")
    switches.set_switch(db, "signups", True, "too many reports", member.id)
    db.commit()
    code = _code(db)
    assert _join(client, _new(make_user), invite_code=code).json()["code"] == "paused"
    assert client.get("/v1/account/admission").json() == {"state": "paused"}
    assert client.get("/v1/groups", headers=auth(member)).status_code == 200  # members notice nothing
    switches.set_switch(db, "signups", False, "resolved", member.id)
    db.commit()
    assert _join(client, _new(make_user)).status_code == 200


def test_member_limit(client, db, make_user, monkeypatch, invite_only):
    make_user("One")
    make_user("Gone", status="deleted")
    make_user("Bot", is_agent=True)
    monkeypatch.setenv("AGORA_MEMBER_LIMIT", "2")
    code, late = _code(db), _code(db)
    assert _join(client, _new(make_user), invite_code=code).status_code == 200
    u = _new(make_user)
    r = _join(client, u, invite_code=late)
    assert r.status_code == 403 and r.json()["code"] == "full"
    assert client.get("/v1/account/admission").json() == {"state": "full"}
    monkeypatch.setenv("AGORA_MEMBER_LIMIT", "3")
    assert _join(client, u, invite_code=late).status_code == 200  # the invite was not used up by "full"
    monkeypatch.setenv("AGORA_MEMBER_LIMIT", "many")
    assert admission.state(db) == "full" and "AGORA_MEMBER_LIMIT" in admission.problems()[0]


def test_members_are_never_locked_out(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_ADMISSION_MODE", "paused")
    monkeypatch.setenv("AGORA_MEMBER_LIMIT", "1")
    old = make_user("Old", age_checked=True)  # passed the check before admission rows existed
    make_user("Another")
    assert client.get("/v1/groups", headers=auth(old)).status_code == 200
    agegate.staff_reset(db, old)  # staff correct a typo: the new check asks for no invite, whatever the mode
    db.commit()
    assert client.get("/v1/account/me", headers=auth(old)).json()["admission"] == {"admitted": True, "state": "open"}
    assert _join(client, old).status_code == 200


def test_a_held_account_stays_admitted_after_a_reset(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_ADMISSION_MODE", "invite")
    teen = make_user("Held", adult_confirmed=False, age_checked=True)
    assert agehold.hold(db, teen)
    agegate.staff_reset(db, teen)
    db.commit()
    assert _join(client, teen).status_code == 200


def test_staff_need_no_invite(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_ADMISSION_MODE", "paused")
    boss = _new(make_user, "Boss")
    assert _join(client, boss, roles="admin").status_code == 200
    assert db.scalar(select(AccountAdmission.via).where(AccountAdmission.user_id == boss.id)) == "staff"


# ---- terms ------------------------------------------------------------------------------------------------------------

def test_terms_are_required_and_recorded_with_version_and_time(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_TERMS_REQUIRED", "1")
    u = _new(make_user)
    r = _join(client, u)
    assert r.status_code == 409 and r.json()["code"] == "terms_required"
    r = _join(client, u, terms_version="terms-old")
    assert r.status_code == 409 and r.json()["code"] == "terms_changed"
    db.refresh(u)
    assert not u.age_checked
    version = client.get("/v1/account/me", headers=auth(u)).json()["terms"]["version"]
    assert _join(client, u, terms_version=version).status_code == 200
    row = db.scalar(select(AccountTermsAcceptance))
    assert row.user_id == u.id and row.version == terms.CURRENT and row.accepted_at is not None
    t = client.get("/v1/account/me", headers=auth(u)).json()["terms"]
    assert t["needs_acceptance"] is False and t["accepted_at"]


def test_test_server_may_switch_the_terms_step_off_but_production_may_not(monkeypatch):
    monkeypatch.setattr(get_settings(), "env", "production")
    monkeypatch.setenv("AGORA_TERMS_REQUIRED", "0")
    assert terms.required()
    monkeypatch.setenv("AGORA_TEST_DEPLOYMENT", "1")
    assert not terms.required()


def test_existing_members_are_asked_once_per_version_and_never_blocked(client, db, make_user, monkeypatch):
    m = make_user("Member")
    assert client.get("/v1/account/me", headers=auth(m)).json()["terms"]["needs_acceptance"] is True
    assert client.get("/v1/groups", headers=auth(m)).status_code == 200  # nothing is blocked meanwhile
    assert client.post("/v1/account/export", headers=auth(m)).status_code == 200
    assert client.post("/v1/account/terms/accept", json={"version": "x"}, headers=auth(m)).status_code == 409
    for _ in range(2):  # twice is fine; the first time stands
        r = client.post("/v1/account/terms/accept", json={"version": terms.CURRENT}, headers=auth(m))
        assert r.status_code == 200 and r.json()["needs_acceptance"] is False
    assert len(db.scalars(select(AccountTermsAcceptance)).all()) == 1
    monkeypatch.setattr(terms, "CURRENT", "terms-next")
    t = client.get("/v1/account/me", headers=auth(m)).json()["terms"]
    assert t["needs_acceptance"] is True and t["accepted_before"] is True


def test_export_and_erasure(client, db, make_user, invite_only):
    u, code = _new(make_user), _code(db)
    assert _join(client, u, invite_code=code, terms_version=terms.CURRENT).status_code == 200
    mods = client.post("/v1/account/export", headers=auth(u)).json()["modules"]
    assert mods["account"]["terms_accepted"][0]["version"] == terms.CURRENT
    assert mods["account"]["joined"]["via"] == "invite" and mods["waitlist"]["invite"]["used_at"]
    erasure.start(db, u.id)
    db.commit()
    db.expire_all()
    assert db.scalars(select(AccountTermsAcceptance)).all() == [] and db.scalars(select(AccountAdmission)).all() == []
    inv = db.scalar(select(WaitlistInvite))
    assert inv.used_by is None and inv.used_at is not None  # the code stays used


def test_staff_view_is_admin_only(client, make_user):
    a = make_user("Admin")
    assert client.get("/v1/account/admin/admission", headers=auth(a)).status_code == 403
    assert client.get("/v1/account/admin/admission", headers=auth(a, "moderator")).status_code == 403
    body = client.get("/v1/account/admin/admission", headers=auth(a, "admin")).json()
    assert body["mode"] == "open" and body["members"] == 1 and body["places_left"] is None
