"""The overall budget for confirmation e-mails, the queue, the slowed/paused/full states, the staff hold and the
honeypot: the form cannot be used to write to strangers in bulk, and it says what is really happening."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from agora.modules.waitlist import jobs, mailer, sending, service, wording
from agora.modules.waitlist.config import waitlist_settings
from agora.modules.waitlist.models import WaitlistCounter, WaitlistEntry
from tests.conftest import auth

V = wording.CURRENT_CONSENT
NOON = datetime(2026, 12, 23, 12, 10, tzinfo=UTC)
J = {"field": "mathematics", "consent": True, "consent_version": V}


@pytest.fixture
def sender(monkeypatch):
    monkeypatch.setenv("AGORA_WAITLIST_OPEN", "1")
    monkeypatch.setenv("AGORA_WAITLIST_CONFIRMATIONS_PER_DAY", "5")
    monkeypatch.setenv("AGORA_WAITLIST_CONFIRMATIONS_PER_HOUR", "3")
    monkeypatch.setenv("AGORA_WAITLIST_JOIN_PER_MINUTE", "0")
    fake = mailer.FakeSender()
    mailer.set_sender(fake)
    yield fake
    mailer.set_sender(None)


def _join(db, n: int, now=NOON, prefix="p") -> None:
    for i in range(n):
        service.join(db, f"{prefix}{i}@example.org", "mathematics", None, True, V, now=now + timedelta(seconds=i))
    db.commit()


def _run(db, now) -> dict:
    out = jobs.send_due_confirmations(db, now=now)
    db.commit()
    db.expire_all()
    return out


def _state(db, now) -> tuple[str, str | None]:
    st = sending.state(db, now)
    return st["state"], st["reason"]


def test_hour_then_day_budget_then_the_rest_goes_out_next_day(db, sender):
    _join(db, 8)
    assert _state(db, NOON) == ("slowed", "long_queue")
    out = _run(db, NOON + timedelta(minutes=1))
    assert out["sent"] == 3 and out["held"] == 1
    assert _state(db, NOON + timedelta(minutes=2)) == ("slowed", "hourly_budget")
    assert _run(db, NOON + timedelta(minutes=5))["sent"] == 0
    assert _run(db, NOON + timedelta(hours=1))["sent"] == 2  # 5 a day
    st = sending.state(db, NOON + timedelta(hours=1))
    assert (st["state"], st["reason"], st["queued"]) == ("paused", "daily_budget", 3)
    assert st["until"] == "2026-12-24T00:00:00+00:00" and st["sent_today"] == 5
    assert _run(db, NOON + timedelta(hours=2))["sent"] == 0
    assert len(list(db.scalars(select(WaitlistEntry)))) == 8  # nobody lost their place
    assert _run(db, NOON + timedelta(hours=13))["sent"] == 3
    assert [m.to for m in sender.sent] == [f"p{i}@example.org" for i in range(8)]  # first come, first served, once each


def test_an_outage_gives_the_budget_back_but_a_refusal_does_not(db, sender):
    _join(db, 2)
    sender.fail_with = OSError("relay down")
    assert _run(db, NOON)["deferred"] == 1
    assert sending.state(db, NOON)["sent_today"] == 0 and _state(db, NOON) == ("slowed", "relay_trouble")
    sender.fail_with = mailer.Refused(550)
    assert _run(db, NOON + timedelta(minutes=2))["refused"] == 2
    assert sending.state(db, NOON)["sent_today"] == 2


def test_many_refused_addresses_stop_sending_for_the_day(db, sender, monkeypatch):
    monkeypatch.setenv("AGORA_WAITLIST_REFUSALS_PER_DAY", "2")
    _join(db, 4)
    sender.fail_with = mailer.Refused(550)
    out = _run(db, NOON)
    assert out["refused"] == 2 and _state(db, NOON) == ("paused", "refusals")
    sender.fail_with = None
    assert _run(db, NOON + timedelta(hours=2))["sent"] == 0
    assert _run(db, NOON + timedelta(days=1))["sent"] == 2


def test_a_queued_sign_up_says_how_long_its_link_really_works(db, sender):
    _join(db, 1)
    _run(db, NOON + timedelta(days=5))
    assert "within 9 days" in sender.sent[0].text
    _join(db, 1, prefix="q")
    _run(db, NOON + timedelta(minutes=1) + timedelta(days=6))
    assert "within 8 days" in sender.sent[1].text


def test_no_link_that_expires_within_the_day_is_sent(db, sender):
    _join(db, 1)
    assert _run(db, NOON + timedelta(days=13, hours=3))["sent"] == 0 and sender.sent == []


def test_the_queue_is_bounded_and_the_form_says_full(client, db, sender, monkeypatch):
    monkeypatch.setenv("AGORA_WAITLIST_CONFIRMATIONS_PER_DAY", "1")
    monkeypatch.setenv("AGORA_WAITLIST_PENDING_DAYS", "4")
    assert sending.queue_limit(waitlist_settings()) == 2
    a, b = (client.post("/v1/waitlist/join", json={**J, "email": f"{x}@example.org"}) for x in "ab")
    assert a.json() == {"status": "check_inbox", "sending": "normal"}
    assert b.status_code == 202 and b.json()["sending"] == "slowed"  # accepted, although it filled the queue
    assert client.get("/v1/waitlist/status").json()["sending"] == "full"
    for who in ("c", "a"):  # a known address gets the same answer as a new one
        r = client.post("/v1/waitlist/join", json={**J, "email": f"{who}@example.org"})
        assert r.status_code == 503 and "cannot take more" in r.json()["detail"]
    db.expire_all()
    assert len(list(db.scalars(select(WaitlistEntry)))) == 2


def test_every_accepted_sign_up_gets_its_message_in_time(db, sender, monkeypatch):
    monkeypatch.setenv("AGORA_WAITLIST_CONFIRMATIONS_PER_DAY", "2")
    monkeypatch.setenv("AGORA_WAITLIST_PENDING_DAYS", "6")
    _join(db, sending.queue_limit(waitlist_settings()))
    for d in range(3):
        _run(db, NOON + timedelta(days=d, minutes=1))
        jobs.purge_expired(db, NOON + timedelta(days=d, minutes=1))
    assert len(sender.sent) == 6 and "within 4 days" in sender.sent[-1].text


def test_staff_hold_and_release(client, db, sender, make_user):
    from agora.modules.staffaudit.models import StaffAccess

    admin, mod = make_user("Admin"), make_user("Mod")
    body = {"held": True, "reason": "someone is feeding us lists"}
    assert client.post("/v1/waitlist/admin/sending", json=body, headers=auth(mod, "moderator")).status_code == 403
    assert client.post("/v1/waitlist/admin/sending", json={"held": True, "reason": "x"},
                       headers=auth(admin, "admin")).status_code == 422
    r = client.post("/v1/waitlist/admin/sending", json=body, headers=auth(admin, "admin"))
    assert r.status_code == 200 and (r.json()["state"], r.json()["reason"], r.json()["until"]) == ("paused", "held_by_staff", None)
    assert client.get("/v1/waitlist/status").json()["sending"] == "paused"
    j = client.post("/v1/waitlist/join", json={**J, "email": "ada@example.org"})
    assert j.status_code == 202 and j.json() == {"status": "check_inbox", "sending": "paused"}
    assert jobs.send_due_confirmations(db)["sent"] == 0 and sender.sent == []
    s = client.get("/v1/waitlist/admin/summary", headers=auth(admin, "admin")).json()
    assert s["sending"]["limits"]["state"] == "paused" and s["sending"]["limits"]["queued"] == 1
    r = client.post("/v1/waitlist/admin/sending", json={**body, "held": False}, headers=auth(admin, "admin"))
    assert r.json()["state"] == "normal"
    db.rollback()
    assert jobs.send_due_confirmations(db)["sent"] == 1
    db.commit()
    acts = [a.action for a in db.scalars(select(StaffAccess).where(StaffAccess.staff_user_id == admin.id))]
    assert "waitlist.hold" in acts and "waitlist.release" in acts


def test_a_hold_stops_a_batch_that_is_already_running(db, sender):
    _join(db, 3)

    class HoldAfterFirst(mailer.FakeSender):
        def send(self, mail, hand_off=None):
            super().send(mail, hand_off)
            sending.set_held(db, True)

    fake = HoldAfterFirst()
    mailer.set_sender(fake)
    assert _run(db, NOON)["sent"] == 1 and len(fake.sent) == 1


def test_honeypot_keeps_nothing_and_answers_like_a_join(client, db, sender):
    good = client.post("/v1/waitlist/join", json={**J, "email": "ada@example.org", "homepage": ""})
    trap = client.post("/v1/waitlist/join", json={**J, "email": "victim@example.org", "homepage": "http://spam.example"})
    assert (trap.status_code, trap.json()) == (good.status_code, good.json())
    db.expire_all()
    assert [e.email for e in db.scalars(select(WaitlistEntry))] == ["ada@example.org"]
    assert db.scalar(select(WaitlistCounter.value).where(WaitlistCounter.name == "honeypot")) == 1


def test_gone_between_claim_and_hand_off_is_not_a_relay_problem(db, sender):
    _join(db, 1)

    class Unsubscribes(mailer.FakeSender):
        def send(self, mail, hand_off=None):
            from agora.modules.waitlist import staff

            staff.erase(db, "p0@example.org")
            return super().send(mail, hand_off)

    fake = Unsubscribes()
    mailer.set_sender(fake)
    out = _run(db, NOON)
    assert out["skipped"] == 1 and out["deferred"] == 0 and fake.sent == []
    assert jobs.next_attempt_at(db) is None and sending.state(db, NOON)["sent_today"] == 0


def test_old_dated_counters_are_removed_and_the_totals_stay(db, sender):
    _join(db, 1)
    _run(db, NOON)
    jobs.purge_expired(db, NOON + timedelta(days=5))
    assert sending.state(db, NOON)["sent_today"] == 1
    jobs.purge_expired(db, NOON + timedelta(days=9))
    names = set(db.scalars(select(WaitlistCounter.name)))
    assert not any(":" in n for n in names) and "join_requests" in names
