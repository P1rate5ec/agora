"""Emergency freeze (moderation/freeze.py): what one staff member can do alone, and everything they cannot."""
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select, update

from agora.core.ids import utcnow
from agora.core.models import User
from agora.modules.moderation import api, freeze, service, settings
from agora.modules.moderation.models import Appeal, AuditLog, ModAction, Report
from agora.modules.notifications.models import EmailOutbox
from agora.modules.security import keycloak
from agora.modules.staffaudit.models import StaffAccess
from tests.conftest import auth

WHY = {"reason": "Threatening several members right now"}


@pytest.fixture(autouse=True)
def on(monkeypatch):
    monkeypatch.setenv("AGORA_STAFF_FREEZE", "moderator")


def post(client, path, who, role="moderator", json=None):
    return client.post(f"/v1/moderation/{path}", json=json, headers=auth(who, role))


def fz(client, who, target, role="moderator", json=None):
    return post(client, f"users/{target.id}/freeze", who, role, json or WHY)


def state(db, u) -> str:
    db.expire_all()
    return db.get(User, u.id).status


def later(db, u, **delta) -> None:
    """As if the freeze had been started that long ago."""
    act = freeze.active_for(db, u.id)
    act.created_at -= timedelta(**delta)
    act.expires_at -= timedelta(**delta)
    db.commit()


def test_off_by_default_and_who_may_use_it(client, db, make_user, monkeypatch):
    mod, admin, u = make_user("Mod"), make_user("Admin", is_admin=True), make_user("Target")
    for value in ("", "off", "everybody"):  # an unknown value is off
        monkeypatch.setenv("AGORA_STAFF_FREEZE", value)
        assert fz(client, admin, u, "admin").status_code == 409
        assert client.get("/v1/moderation/freeze", headers=auth(admin, "admin")).json()["allowed"] is False
    monkeypatch.setenv("AGORA_STAFF_FREEZE", "admin")
    assert fz(client, mod, u).status_code == 403 and state(db, u) == "active"
    assert client.get("/v1/moderation/freeze", headers=auth(mod, "moderator")).json()["allowed"] is False
    assert fz(client, admin, u, "admin").status_code == 201 and state(db, u) == "banned"


def test_one_moderator_freezes_at_once(client, db, make_user, chat, social):
    mod, u, friend = make_user("Mod"), make_user("Target", keycloak_sub="kc-target"), make_user("Friend")
    assert client.get("/v1/moderation/blocks", headers=auth(u)).status_code == 200
    r = fz(client, mod, u)
    assert r.status_code == 201 and r.json()["status"] == "frozen" and r.json()["content"] == "hidden"
    # Every existing session stops, on Agora and in the engines; nobody can reach the member.
    assert client.get("/v1/moderation/blocks", headers=auth(u)).status_code == 403
    assert client.post("/v1/requests", json={"to_user_id": friend.id, "note": "hi"}, headers=auth(u)).status_code == 403
    assert chat.called("deactivate_user") and social.called("suspend_account")
    assert not keycloak.get_admin().has_realm_role("kc-target", "agora-member")
    db.expire_all()
    assert not api.is_reachable(db, u.id) and not api.may_reach(db, friend.id, u.id)
    # Told why, until when and where to appeal, by e-mail because the app is closed to them.
    mail = db.scalars(select(EmailOutbox).where(EmailOutbox.user_id == u.id)).one()
    assert "/account-status" in mail.text and WHY["reason"] in mail.text and "UTC" in mail.text
    mine = client.get("/v1/moderation/me/actions", headers=auth(u)).json()
    assert mine[0]["kind"] == "freeze" and mine[0]["active"] and mine[0]["expires_at"] and mine[0]["reason"] == WHY["reason"]
    # Logged twice: the moderation log and the staff access log the member can see.
    assert db.scalars(select(AuditLog).where(AuditLog.action == "freeze.start")).one().actor_id == mod.id
    assert "moderation.freeze" in {a.action for a in db.scalars(select(StaffAccess))}


def test_it_ends_by_itself_and_restores_the_account(client, db, make_user, chat, social):
    mod, u = make_user("Mod"), make_user("Target")
    fz(client, mod, u)
    assert api.expire_freezes(db) == {"expired": 0}
    db.commit()
    assert state(db, u) == "banned"
    later(db, u, hours=73)
    assert api.expire_freezes(db) == {"expired": 1}
    db.commit()
    assert state(db, u) == "active" and chat.called("reactivate_user") and social.called("unsuspend_account")
    assert client.get("/v1/moderation/blocks", headers=auth(u)).status_code == 200
    # The waiting suspension proposal goes with it, so nobody confirms it days later by mistake.
    assert db.scalars(select(Report).where(Report.target_user_id == u.id)).one().status == "resolved"
    assert api.expire_freezes(db) == {"expired": 0}


def test_a_late_job_does_not_keep_the_member_out(client, db, make_user):
    mod, u = make_user("Mod"), make_user("Target")
    fz(client, mod, u)
    later(db, u, hours=80)
    assert client.get("/v1/moderation/me/actions", headers=auth(u)).json()[0]["active"] is False
    assert state(db, u) == "active"


def test_a_second_person_makes_it_a_suspension_and_the_first_cannot(client, db, make_user):
    mod, mod2, u = make_user("Mod"), make_user("Mod2"), make_user("Target")
    rid = fz(client, mod, u).json()["report_id"]
    for action in ("suspend", "ban"):  # the one who froze can neither confirm nor turn it into a ban
        post(client, f"queue/{rid}/resolve", mod, json={"action": action})
        assert not db.scalars(select(ModAction).where(ModAction.kind == action)).all()
    post(client, f"queue/{rid}/resolve", mod, json={"action": "suspend"})  # propose it again
    assert post(client, f"queue/{rid}/resolve", mod2, json={"action": "suspend"}).json()["status"] == "resolved"
    later_now = utcnow() + timedelta(days=30)
    assert api.expire_freezes(db, now=later_now) == {"expired": 0} and state(db, u) == "banned"
    assert post(client, f"users/{u.id}/unfreeze", mod).status_code == 409  # lifting it now takes two people
    assert state(db, u) == "banned"


def test_the_second_person_cannot_raise_a_suspension_to_a_ban_alone(client, db, make_user):
    mod, mod2, mod3, u = make_user("M1"), make_user("M2"), make_user("M3"), make_user("Target")
    rid = fz(client, mod, u).json()["report_id"]
    r = post(client, f"queue/{rid}/resolve", mod2, json={"action": "ban"}).json()
    assert r["status"] == "awaiting_second" and r["proposed_by"] == mod2.id
    assert post(client, f"queue/{rid}/resolve", mod2, json={"action": "ban"}).status_code == 403
    assert post(client, f"queue/{rid}/resolve", mod3, json={"action": "ban"}).json()["resolution"] == "ban"


def test_a_freeze_never_confirms_a_colleagues_proposal(client, db, make_user):
    mod, mod2, u = make_user("Mod"), make_user("Mod2"), make_user("Target")
    api.staff_action(db, mod2.id, False, u.id, "suspend", "seen before")
    db.commit()
    assert fz(client, mod, u).json()["report_id"] is None
    assert not db.scalars(select(ModAction).where(ModAction.kind == "suspend")).all()
    assert post(client, f"users/{u.id}/unfreeze", mod).status_code == 200
    assert db.scalars(select(Report)).one().status == "awaiting_second"  # the colleague's proposal stands


def test_who_cannot_be_frozen(client, db, make_user):
    mod, admin, u = make_user("Mod"), make_user("Admin", is_admin=True), make_user("Member")
    other_admin, bot = make_user("Admin2", is_admin=True), make_user("Bot", is_agent=True, owner_user_id=u.id)
    assert fz(client, mod, admin).status_code == 403
    assert fz(client, admin, other_admin, "admin").status_code == 403
    assert fz(client, mod, mod).status_code == 403 and fz(client, admin, admin, "admin").status_code == 403
    assert fz(client, mod, bot).status_code == 400
    assert post(client, "users/nobody/freeze", mod, json=WHY).status_code == 404
    assert fz(client, u, mod, "").status_code == 403  # a member
    assert fz(client, bot, u, "moderator").status_code == 403  # an AI agent, whatever its token says
    assert {x.status for x in db.scalars(select(User))} == {"active"}


def test_a_moderator_cannot_lock_out_other_staff(client, db, make_user):
    mod, colleague, admin = make_user("Mod"), make_user("Colleague"), make_user("Admin", is_admin=True)
    rep = service.create_report(db, None, "user", mod.id, "spam", source="auto")
    db.commit()
    post(client, f"queue/{rep.id}/assign", colleague)
    assert fz(client, mod, colleague).status_code == 403 and state(db, colleague) == "active"
    assert fz(client, admin, colleague, "admin").status_code == 201  # an admin can stop a taken-over staff account
    assert client.get("/v1/moderation/queue", headers=auth(colleague, "moderator")).status_code == 403


def test_a_frozen_member_filing_reports_or_appeals_does_not_count_as_staff(client, db, make_user):
    mod, u = make_user("Mod"), make_user("Member")
    client.post(f"/v1/moderation/blocks/{mod.id}", headers=auth(u))
    client.post("/v1/moderation/reports", json={"kind": "user", "target_id": mod.id, "reason": "spam"}, headers=auth(u))
    assert fz(client, mod, u).status_code == 201


@pytest.mark.parametrize("reason", ["", "short", " " * 40, "a         b"])
def test_a_reason_is_required(client, db, make_user, reason):
    mod, u = make_user("Mod"), make_user("Target")
    assert fz(client, mod, u, json={"reason": reason}).status_code in (400, 422) and state(db, u) == "active"


def test_daily_limits(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_STAFF_FREEZE_PER_DAY", "2")
    monkeypatch.setenv("AGORA_STAFF_FREEZE_ALL_PER_DAY", "3")
    m1, m2, admin = make_user("M1"), make_user("M2"), make_user("Admin", is_admin=True)
    members = [make_user() for _ in range(6)]
    assert [fz(client, m1, u).status_code for u in members[:3]] == [201, 201, 429]
    assert client.get("/v1/moderation/freeze", headers=auth(m1, "moderator")).json()["left_today"] == 0
    post(client, f"users/{members[0].id}/unfreeze", m1)  # lifting gives nothing back
    assert fz(client, m1, members[2]).status_code == 429
    assert [fz(client, m2, u).status_code for u in members[2:4]] == [201, 429]  # all moderators together: 3
    assert fz(client, admin, members[3], "admin").status_code == 201  # an admin can still act
    assert state(db, members[4]) == "active"


def test_it_cannot_be_renewed_by_the_same_person(client, db, make_user, monkeypatch):
    m1, m2, u = make_user("M1"), make_user("M2"), make_user("Target")
    assert fz(client, m1, u).status_code == 201
    assert fz(client, m1, u).status_code == 409 and fz(client, m2, u).status_code == 409  # already frozen
    later(db, u, hours=73)
    api.expire_freezes(db)
    db.commit()
    assert fz(client, m1, u).status_code == 403 and state(db, u) == "active"
    assert fz(client, m2, u).status_code == 201  # a different person may
    post(client, f"users/{u.id}/unfreeze", m2)
    monkeypatch.setenv("AGORA_STAFF_FREEZE_REPEAT_DAYS", "0")
    assert fz(client, m1, u).status_code == 201


def test_lifting_it_early(client, db, make_user, monkeypatch):
    mod, admin, u, v = make_user("Mod"), make_user("Admin", is_admin=True), make_user("U"), make_user("V")
    fz(client, mod, u)
    fz(client, admin, v, "admin")
    assert post(client, f"users/{v.id}/unfreeze", mod).status_code == 403  # an admin's freeze needs an admin
    assert post(client, f"users/{u.id}/unfreeze", u, "").status_code == 403
    monkeypatch.setenv("AGORA_STAFF_FREEZE", "off")  # switching the tool off leaves nobody stuck
    assert post(client, f"users/{u.id}/unfreeze", mod, json={"note": "wrong person"}).status_code == 200
    assert post(client, f"users/{v.id}/unfreeze", admin, "admin").status_code == 200
    assert state(db, u) == state(db, v) == "active"
    assert post(client, f"users/{u.id}/unfreeze", mod).status_code == 409


def test_unfreeze_never_opens_a_banned_account(client, db, make_user):
    m1, m2, u = make_user("M1"), make_user("M2"), make_user("T")
    api.staff_action(db, m1.id, False, u.id, "ban", "x")
    api.staff_action(db, m2.id, False, u.id, "ban", "x")
    db.commit()
    assert fz(client, m1, u).status_code == 409 and post(client, f"users/{u.id}/unfreeze", m1).status_code == 409
    assert state(db, u) == "banned"


def test_appeal(client, db, make_user):
    mod, mod2, admin, u, v = make_user("Mod"), make_user("Mod2"), make_user("Admin", is_admin=True), make_user("U"), make_user("V")

    def appeal(member) -> str:
        aid = client.get("/v1/moderation/me/actions", headers=auth(member)).json()[0]["id"]
        r = client.post(f"/v1/moderation/actions/{aid}/appeal", json={"text": "not me"}, headers=auth(member))
        assert r.status_code == 201
        return r.json()["id"]

    def decide(who, ap, overturn, role="moderator"):
        return post(client, f"appeals/{ap}/decide", who, role, {"overturn": overturn, "note": "looked again"})

    fz(client, mod, u)
    ap = appeal(u)
    assert decide(mod, ap, False).status_code == 403  # not against the member in one's own case
    assert decide(mod, ap, True).status_code == 200 and state(db, u) == "active"  # but one may correct oneself
    fz(client, admin, v, "admin")
    ap = appeal(v)
    assert decide(mod2, ap, True).status_code == 403 and state(db, v) == "banned"
    assert post(client, f"users/{v.id}/unfreeze", admin, "admin").status_code == 200
    db.expire_all()
    assert db.get(Appeal, ap).status == "overturned"  # answered by the lifting


@pytest.mark.parametrize(("before", "passed", "after"), [
    ("deactivated", True, "deactivated"), ("pending", False, "pending"), ("pending", True, "active"), ("active", True, "active")])
def test_the_account_goes_back_to_what_it_was(db, make_user, before, passed, after):
    mod, u = make_user("Mod"), make_user("T", status=before, adult_confirmed=passed)
    freeze.freeze(db, mod.id, False, u.id, WHY["reason"])
    assert u.status == "banned"
    freeze.lift(db, mod.id, False, u.id)
    assert u.status == after


def test_a_two_person_unban_restores_a_deactivated_account_too(db, make_user):
    m1, m2, u = make_user("M1"), make_user("M2"), make_user("T", status="deactivated")
    freeze.freeze(db, m1.id, False, u.id, WHY["reason"])
    for action in ("ban", "unban"):
        for m in (m1, m2):
            api.staff_action(db, m.id, False, u.id, action, "x")
    assert u.status == "deactivated" and freeze.active_for(db, u.id) is None
    assert not db.scalars(select(Report).where(Report.status != "resolved")).all()


def test_a_deleted_account_stays_deleted(db, make_user):
    from agora.modules.account import api as account

    mod, u = make_user("Mod"), make_user("T")
    freeze.freeze(db, mod.id, False, u.id, WHY["reason"])
    account.delete_account(db, u.id)
    assert api.expire_freezes(db, now=utcnow() + timedelta(days=9)) == {"expired": 1} and u.status == "deleted"


def test_settings_are_clamped(monkeypatch):
    for value, hours in (("100000", 168), ("0", 1), ("-5", 1), ("three", 72), ("", 72)):
        monkeypatch.setenv("AGORA_STAFF_FREEZE_HOURS", value)
        assert settings.freeze().hours == hours


def confirm_suspension(client, db, who, member, **kw):
    rep = db.scalars(select(Report).where(Report.target_user_id == member.id, Report.proposed_action == "suspend",
                                          Report.status != "resolved")).one()
    return post(client, f"queue/{rep.id}/resolve", who, json={"action": "suspend", "note": "confirmed"}, **kw)


def test_an_appeal_against_the_freeze_moves_to_the_suspension_that_replaces_it(client, db, make_user):
    m1, m2, m3, u = make_user("M1"), make_user("M2"), make_user("M3"), make_user("U")
    fz(client, m1, u)
    aid = freeze.active_for(db, u.id).id
    ap = client.post(f"/v1/moderation/actions/{aid}/appeal", json={"text": "not me"}, headers=auth(u)).json()["id"]
    assert confirm_suspension(client, db, m2, u).status_code == 200 and state(db, u) == "banned"
    act = db.get(ModAction, db.get(Appeal, ap).action_id)
    assert act.kind == "suspend" and act.active
    for own in (m1, m2):  # neither of the two who closed the account
        assert post(client, f"appeals/{ap}/decide", own, json={"overturn": True}).status_code == 403
    assert post(client, f"appeals/{ap}/decide", m3, json={"overturn": True}).status_code == 200
    assert state(db, u) == "active" and db.get(Appeal, ap).status == "overturned"


def test_an_appeal_against_a_freeze_that_was_replaced_counts_for_the_suspension(client, db, make_user):
    m1, m2, m3, u = make_user("M1"), make_user("M2"), make_user("M3"), make_user("U")
    fz(client, m1, u)
    path = f"/v1/moderation/actions/{freeze.active_for(db, u.id).id}/appeal"  # the address in the first e-mail
    confirm_suspension(client, db, m2, u)
    ap = client.post(path, json={"text": "not me"}, headers=auth(u)).json()["id"]
    assert client.post(path, json={"text": "again"}, headers=auth(u)).status_code == 409
    assert post(client, f"appeals/{ap}/decide", m3, json={"overturn": True}).status_code == 200 and state(db, u) == "active"


def test_a_suspension_holds_when_the_freeze_ends_while_it_is_confirmed(db, make_user, monkeypatch):
    """The end of the freeze commits while the confirming session waits for its turn, with the old status in memory."""
    m1, m2, u = make_user("M1"), make_user("M2"), make_user("U")
    freeze.freeze(db, m1.id, False, u.id, WHY["reason"])
    db.commit()
    assert db.get(User, u.id).status == "banned"  # what this session remembers
    waited = []

    def serialize(session, key):
        if key == f"moderation.staff_action:{u.id}" and not waited:
            session.execute(update(User).where(User.id == u.id).values(status="active").execution_options(synchronize_session=False))
        waited.append(key)

    monkeypatch.setattr(service, "serialize", serialize)
    service.ban_user(db, u.id, m2.id, "suspend")
    db.commit()
    assert f"moderation.staff_action:{u.id}" in waited and state(db, u) == "banned"


def test_two_moderators_cannot_unban_what_an_admin_froze(client, db, make_user):
    m1, m2, admin, u, v = make_user("M1"), make_user("M2"), make_user("Admin", is_admin=True), make_user("U"), make_user("V")
    fz(client, admin, u, "admin")
    assert [post(client, f"users/{u.id}/unban", m, json={}).status_code for m in (m1, m2)] == [403, 403]
    assert state(db, u) == "banned"
    assert post(client, f"users/{u.id}/unban", admin, "admin", json={}).status_code == 200
    fz(client, m1, v)  # a moderator's freeze: two moderators may
    assert [post(client, f"users/{v.id}/unban", m, json={}).status_code for m in (m1, m2)] == [200, 200]
    assert state(db, v) == "active"
    with pytest.raises(HTTPException):
        fz(client, admin, v, "admin")
        service.unban_user(db, v.id, m2.id)
    db.rollback()
    assert state(db, v) == "banned"
