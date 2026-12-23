"""Invites: who may be written to, what the message carries, sending under failure, and the staff actions."""
from __future__ import annotations

import re
from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core.config import get_settings
from agora.core.ids import utcnow
from agora.modules.staffaudit.models import StaffAccess
from agora.modules.tripwire import switches
from agora.modules.waitlist import api, handlers, invite_jobs, invites, mailer, service, wording
from agora.modules.waitlist.models import WaitlistEntry, WaitlistInvite
from tests.conftest import auth

BASE = "/v1/waitlist/admin/invites"
WHY = "first pilot group"


@pytest.fixture
def sender(monkeypatch):
    monkeypatch.setenv("AGORA_WAITLIST_SENDER_NAME", "Example Sender Inc.")
    monkeypatch.setenv("AGORA_WAITLIST_SENDER_ADDRESS", "1 Example Street, Halifax NS B3H 0A0, Canada")
    monkeypatch.setenv("AGORA_ADMISSION_MODE", "invite")
    fake = mailer.FakeSender()
    mailer.set_sender(fake)
    yield fake
    mailer.set_sender(None)


@pytest.fixture
def admin(make_user):
    return auth(make_user("Admin", email="admin@example.org"), "admin")


def _entry(db, email, field="mathematics", lang="en", status="confirmed", age_days=0) -> WaitlistEntry:
    t = utcnow() - timedelta(days=age_days)
    e = WaitlistEntry(email=email, field=field, lang=lang, status=status, consent_version=wording.CURRENT_CONSENT,
                      consent_sender="Example Sender Inc.", consented_at=t, expires_at=t + timedelta(days=14),
                      confirmed_at=t if status == "confirmed" else None)
    db.add(e)
    db.commit()
    return e


def _run(db, now=None):
    out = invite_jobs.send_invites(db, now)
    db.commit()
    db.expire_all()
    return out


def _invite(db, email) -> WaitlistInvite:
    db.expire_all()
    return db.scalar(select(WaitlistInvite).join(WaitlistEntry, WaitlistEntry.id == WaitlistInvite.entry_id)
                     .where(WaitlistEntry.email == email))


def _code_in(mail) -> str:
    return re.search(r"AGORA(-[0-9A-Z]{5}){4}", mail.text).group(0)


def test_batch_invites_the_oldest_confirmed_first_and_previews_the_count(client, db, sender, admin, make_user):
    _entry(db, "new@example.org", age_days=1)
    _entry(db, "old@example.org", age_days=9)
    _entry(db, "mid@example.org", age_days=5, field="physics_astronomy")
    _entry(db, "unconfirmed@example.org", status="pending", age_days=20)
    _entry(db, "member@example.org", age_days=30)
    make_user("Member", email="Member@example.org")
    p = client.post(f"{BASE}/preview", json={"count": 2}, headers=admin).json()
    assert p["eligible"] == 3 and p["will_invite"] == 2 and p["places_left"] is None
    assert client.post(f"{BASE}/preview", json={"count": 9, "field": "physics_astronomy"}, headers=admin).json()["will_invite"] == 1
    r = client.post(f"{BASE}/batch", json={"count": 2, "reason": WHY}, headers=admin)
    assert r.status_code == 202 and r.json() == {"queued": 2} and sender.sent == []  # sent by the job, after commit
    assert _run(db)["sent"] == 2
    assert [m.to for m in sender.sent] == ["old@example.org", "mid@example.org"]
    assert client.post(f"{BASE}/batch", json={"count": 50, "reason": WHY}, headers=admin).json() == {"queued": 1}  # only the rest
    _run(db)
    _run(db)
    assert len(sender.sent) == 3  # one message each
    assert WHY in [a.reason for a in db.scalars(select(StaffAccess).where(StaffAccess.action == "waitlist.invite_batch"))]


@pytest.mark.parametrize("lang,phrase", [("en", "There is a place for you now"), ("fr", "Une place est maintenant libre")])
def test_message_has_the_casl_parts_and_a_working_code(client, db, sender, lang, phrase, make_user, admin):
    e = _entry(db, "ada@example.org", lang=lang)
    client.post(f"{BASE}/one", json={"email": " ADA@example.org", "reason": WHY}, headers=admin)
    _run(db)
    m = sender.sent[0]
    assert phrase in m.text and "Example Sender Inc., 1 Example Street, Halifax" in m.text
    assert service.unsubscribe_page_url(e.id) in m.text and "{" not in m.text
    assert m.headers["List-Unsubscribe"] == f"<{service.one_click_url(e.id)}>" and m.headers["List-Unsubscribe-Post"]
    code = _code_in(m)
    assert f"/invite#code={code}" in m.text
    assert client.post("/v1/waitlist/invites/check", json={"code": code}).json() == {"status": "ready"}
    new = make_user("New", adult_confirmed=False, email="ada@her-institute.example", zulip_user_id=None, mastodon_account_id=None)
    r = client.post("/v1/account/confirm-age", json={"birth_date": "1990-01-01", "invite_code": code}, headers=auth(new))
    assert r.status_code == 200
    out = client.get(BASE, headers=admin).json()
    assert out["counts"]["joined"] == 1 and out["items"][0]["status"] == "joined"
    assert out["items"][0]["address"] == "ad…@example.org" and "ada@" not in str(out)


def test_never_to_someone_who_unsubscribed(client, db, sender, admin):
    a, b = _entry(db, "a@example.org"), _entry(db, "b@example.org")
    service.unsubscribe(db, service.unsubscribe_token(a.id))
    db.commit()
    r = client.post(f"{BASE}/one", json={"email": "a@example.org", "reason": WHY}, headers=admin)
    assert r.status_code == 404 and "link" in r.json()["detail"]
    client.post(f"{BASE}/batch", json={"count": 5, "reason": WHY}, headers=admin)
    service.unsubscribe(db, service.unsubscribe_token(b.id))  # after staff pressed the button, before it is sent
    db.commit()
    assert _run(db)["left"] == 1 and sender.sent == []
    assert db.scalars(select(WaitlistInvite)).all() == []


def test_unsubscribing_or_revoking_during_the_send_stops_it(client, db, sender, admin):
    _entry(db, "a@example.org")
    _entry(db, "b@example.org")
    client.post(f"{BASE}/batch", json={"count": 5, "reason": WHY}, headers=admin)

    class Late(mailer.FakeSender):
        def send(self, mail, hand_off=None):
            if mail.to.startswith("a@"):
                e = db.scalar(select(WaitlistEntry).where(WaitlistEntry.email == mail.to))
                service.unsubscribe(db, service.unsubscribe_token(e.id))
            else:
                invites.revoke(db, _invite(db, mail.to).id)
            super().send(mail, hand_off)

    late = Late()
    mailer.set_sender(late)
    out = _run(db)
    assert late.sent == [] and out["skipped"] == 2 and out["deferred"] == 0
    _run(db)
    assert late.sent == [] and _invite(db, "b@example.org").revoked_at is not None


def test_outage_queues_again_and_a_possible_send_is_never_repeated(client, db, sender, admin):
    _entry(db, "a@example.org")
    client.post(f"{BASE}/batch", json={"count": 1, "reason": WHY}, headers=admin)
    sender.fail_with = ConnectionRefusedError("down")
    t = utcnow()
    assert _run(db, t)["deferred"] == 1
    inv = _invite(db, "a@example.org")
    assert inv.delivery == "queued" and inv.code_hash is None
    assert "backing_off" in _run(db, t + timedelta(seconds=30))
    sender.fail_with, sender.fail_after_hand_off = None, mailer.MaybeSent(stage="data")
    assert _run(db, t + timedelta(minutes=5))["unsure"] == 1
    inv = _invite(db, "a@example.org")
    assert inv.delivery == "unsure" and inv.code_hash  # the person may have the message: the code stays good
    sender.fail_after_hand_off = None
    _run(db, t + timedelta(hours=2))
    assert sender.sent == []


def test_refusal_and_crashed_worker(client, db, sender, admin):
    _entry(db, "a@example.org")
    client.post(f"{BASE}/batch", json={"count": 1, "reason": WHY}, headers=admin)
    sender.fail_with = mailer.Refused(550, "recipient")
    assert _run(db)["refused"] == 1
    inv = _invite(db, "a@example.org")
    assert inv.delivery == "refused" and inv.code_hash is None
    sender.fail_with = None
    for state, after in (("claimed", "sent"), ("handed_off", "unsure")):
        db.execute(WaitlistInvite.__table__.update().values(delivery=state, code_hash=f"h-{state}", sent_at=utcnow() - timedelta(hours=1)))
        db.commit()
        _run(db)
        assert _invite(db, "a@example.org").delivery == after


def test_resend_makes_a_new_code_and_revoke_kills_it(client, db, sender, admin):
    _entry(db, "a@example.org")
    client.post(f"{BASE}/one", json={"email": "a@example.org", "reason": WHY}, headers=admin)
    _run(db, utcnow() - timedelta(hours=1))
    first = _code_in(sender.sent[0])
    iid = _invite(db, "a@example.org").id
    again = client.post(f"{BASE}/one", json={"email": "a@example.org", "reason": WHY}, headers=admin).json()
    assert again["result"] == "already" and again["invite"]["id"] == iid
    assert client.post(f"{BASE}/{iid}/resend", headers=admin).json()["status"] == "waiting"
    assert client.post(f"{BASE}/{iid}/resend", headers=admin).status_code == 409  # already waiting
    assert not invites.usable(db, first)
    _run(db)
    second = _code_in(sender.sent[1])
    assert invites.usable(db, second) and second != first
    assert client.post(f"{BASE}/{iid}/resend", headers=admin).status_code == 409  # just sent
    assert client.post(f"{BASE}/{iid}/revoke", headers=admin).json()["status"] == "revoked"
    db.expire_all()
    assert not invites.usable(db, second)
    assert client.post(f"{BASE}/batch", json={"count": 9, "reason": WHY}, headers=admin).json() == {"queued": 0}  # revoked stays revoked


def test_nothing_is_sent_while_nobody_can_join_or_mail_is_not_set_up(client, db, sender, admin, monkeypatch):
    _entry(db, "a@example.org")
    client.post(f"{BASE}/batch", json={"count": 1, "reason": WHY}, headers=admin)
    switches.set_switch(db, "signups", True, "pause", "x")
    db.commit()
    assert _run(db)["held"] == "paused" and client.get(BASE, headers=admin).json()["held"] == "paused"
    switches.set_switch(db, "signups", False, "go", "x")
    monkeypatch.setenv("AGORA_MEMBER_LIMIT", "1")
    db.commit()
    assert _run(db)["held"] == "full"
    monkeypatch.setenv("AGORA_MEMBER_LIMIT", "0")
    monkeypatch.setattr(get_settings(), "env", "production")
    assert _run(db)["held"] == "email" and sender.sent == []


def test_link_is_shown_once_and_expires(client, db, sender, admin):
    r = client.post(f"{BASE}/link", json={"reason": "for a colleague at a talk"}, headers=admin)
    assert r.status_code == 201 and r.json()["url"].endswith(r.json()["code"])
    code, iid = r.json()["code"], r.json()["invite"]["id"]
    assert code not in str(client.get(BASE, headers=admin).json())
    assert invites.usable(db, code) and not invites.usable(db, code, utcnow() + timedelta(days=15))
    assert client.post(f"{BASE}/{iid}/resend", headers=admin).status_code == 409
    assert _run(db)["sent"] == 0 and sender.sent == []
    assert invites.counts(db, utcnow() + timedelta(days=15))["expired"] == 1


def test_erasure_removes_the_members_own_waitlist_row_only(db, make_user):
    for email, own in (("me@example.org", True), ("friend@example.org", False)):
        eid = _entry(db, email).id
        u = make_user(email=email if own else "other@example.org")
        db.add(WaitlistInvite(entry_id=eid, delivery="sent", code_hash=eid, invited_by="x", used_at=utcnow(), used_by=u.id))
        db.commit()
        out = api.export_user_data(db, u.id)
        assert (out["entry"] is not None) is own and out["invite"]["used_at"]
        handlers.on_user_deleted(db, {"user_id": u.id})
        db.commit()
        db.expire_all()
        assert (db.get(WaitlistEntry, eid) is None) is own
        inv = db.query(WaitlistInvite).filter_by(code_hash=eid).one()
        assert inv.used_by is None and inv.used_at is not None  # used stays used, by nobody in particular


@pytest.mark.parametrize("method,path,body", [
    ("GET", "", None), ("POST", "/preview", {"count": 1}), ("POST", "/batch", {"count": 1, "reason": WHY}),
    ("POST", "/one", {"email": "a@example.org", "reason": WHY}), ("POST", "/link", {"reason": WHY}),
    ("POST", "/x/resend", None), ("POST", "/x/revoke", None)])
def test_staff_routes_are_for_human_admins(client, make_user, method, path, body):
    for who in (auth(make_user()), auth(make_user(), "moderator"), auth(make_user(is_agent=True), "admin")):
        assert client.request(method, BASE + path, json=body, headers=who).status_code == 403
