"""One address the relay turns away for now never holds up the others, and invites obey the sending limits."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core.ids import utcnow
from agora.modules.waitlist import invite_jobs, jobs, mailer, retry, sending
from agora.modules.waitlist.config import waitlist_settings
from agora.modules.waitlist.models import WaitlistEntry
from tests.waitlist.test_invites import BASE, WHY, _entry, _invite, _run, admin, sender  # noqa: F401

FULL = "full-mailbox@example.org"


@pytest.fixture
def full_mailbox(sender, monkeypatch):  # noqa: F811
    real, tried = sender.send, []

    def send(mail, hand_off=None):
        tried.append(mail.to)
        if mail.to.startswith("full"):
            raise mailer.NotSentToRecipient(452, "recipient")
        return real(mail, hand_off)

    monkeypatch.setattr(sender, "send", send)
    return tried


def _batch(client, admin, n):  # noqa: F811
    assert client.post(f"{BASE}/batch", json={"count": n, "reason": WHY}, headers=admin).status_code == 202


def _budget_used(db, now):
    return sending._values(db, sending.day_name("mail_day:", now))[sending.day_name("mail_day:", now)]


def test_one_full_mailbox_does_not_stop_the_invites_and_is_given_up_in_the_end(client, db, sender, admin, full_mailbox):  # noqa: F811
    _entry(db, FULL, age_days=9)
    _entry(db, "ok1@example.org", age_days=5)
    _entry(db, "ok2@example.org", age_days=4)
    _batch(client, admin, 3)
    now = utcnow()
    assert {k: v for k, v in _run(db, now).items() if v} == {"sent": 2, "waiting": 1}
    assert [m.to for m in sender.sent] == ["ok1@example.org", "ok2@example.org"]
    assert _budget_used(db, now) == 2  # the one turned away gave its unit back
    assert _run(db, now + timedelta(minutes=1))["waiting"] == 0 and full_mailbox.count(FULL) == 1  # not every minute
    for d in range(1, 30):
        _run(db, now + timedelta(days=d))
    assert full_mailbox.count(FULL) == retry.MAX_TRIES and _invite(db, FULL).delivery == "refused"
    item = next(i for i in client.get(BASE, headers=admin).json()["items"] if i["status"] == "refused")
    assert client.post(f"{BASE}/{item['id']}/resend", headers=admin).status_code in (200, 202)
    assert _invite(db, FULL).tries == 0


def test_one_full_mailbox_does_not_stop_the_confirmations(db, sender, full_mailbox):  # noqa: F811
    _entry(db, FULL, status="pending", age_days=3)
    _entry(db, "ok@example.org", status="pending", age_days=1)
    now = utcnow()
    out = jobs.send_due_confirmations(db, now)
    assert (out["sent"], out["waiting"], out["deferred"]) == (1, 1, 0) and jobs.next_attempt_at(db) is None
    e = db.query(WaitlistEntry).filter_by(email=FULL).one()
    db.refresh(e)
    assert e.status == "pending" and e.tries == 1 and e.next_try_at is not None
    e.tries, e.next_try_at = retry.MAX_TRIES - 1, None
    db.commit()
    assert jobs.send_due_confirmations(db, now)["refused"] == 1
    assert db.query(WaitlistEntry).filter_by(email=FULL).count() == 0


@pytest.mark.parametrize("what", ["invites", "confirmations"])
def test_a_relay_that_turns_everyone_away_is_backed_off_from(client, db, sender, admin, full_mailbox, what):  # noqa: F811
    for i in range(6):
        _entry(db, f"full{i}@example.org", status="confirmed" if what == "invites" else "pending", age_days=6 - i)
    if what == "invites":
        _batch(client, admin, 6)
    now = utcnow()
    run = invite_jobs.send_invites if what == "invites" else jobs.send_due_confirmations
    assert run(db, now)["waiting"] == retry.RELAY_AFTER == len(full_mailbox)
    assert jobs.next_attempt_at(db) > now


def test_invites_share_the_budget_and_stop_with_the_confirmations(client, db, sender, admin, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AGORA_WAITLIST_CONFIRMATIONS_PER_HOUR", "2")
    for i in range(5):
        _entry(db, f"p{i}@example.org", age_days=9 - i)
    _batch(client, admin, 5)
    now = utcnow().replace(minute=5)
    out = _run(db, now)
    assert out["sent"] == 2 and out["held"] == "hourly_budget"
    assert invite_jobs.held_because(db, now=now) == "hourly_budget"
    sending.set_held(db, True)
    db.commit()
    later = now + timedelta(hours=1)
    assert _run(db, later)["held"] == "held_by_staff" and client.get(BASE, headers=admin).json()["held"] == "held_by_staff"
    sending.set_held(db, False)
    db.commit()
    assert _run(db, later)["sent"] == 2


def test_refused_invites_count_toward_the_daily_stop(client, db, sender, admin, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AGORA_WAITLIST_REFUSALS_PER_DAY", "1")
    _entry(db, "gone@example.org", age_days=9)
    _entry(db, "ok@example.org", age_days=1)
    _batch(client, admin, 2)

    def send(mail, hand_off=None):
        raise mailer.Refused(550, "recipient")

    monkeypatch.setattr(sender, "send", send)
    now = utcnow()
    out = _run(db, now)
    assert out["refused"] == 1 and out["held"] == "refusals"
    assert sending.blocked_until(db, now, waitlist_settings())[0] == "refusals"
