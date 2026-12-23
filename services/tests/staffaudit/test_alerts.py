"""Staff are told that work arrived: counts and links only, batched, urgent reports at once, a daily reminder."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core import sideeffects
from agora.core.ids import utcnow
from agora.core.sideeffects import SideEffect
from agora.modules.moderation import service as moderation
from agora.modules.moderation.models import Appeal
from agora.modules.notifications import emailer
from agora.modules.notifications.models import NotificationItem
from agora.modules.staffaudit import alerts
from agora.modules.staffaudit.models import StaffAccess
from agora.modules.support import service as support
from agora.modules.support.models import Ticket

T0 = timedelta(minutes=1)


@pytest.fixture
def outbox(monkeypatch):
    monkeypatch.setenv("AGORA_STAFF_ALERT_EMAILS", "desk@example.org, second@example.org,desk@example.org, not an address")
    f = emailer.FakeEmailSender()
    emailer.set_email_sender(f)
    yield f
    emailer.set_email_sender(None)


@pytest.fixture
def staff(db, make_user):
    admin, mod, old, member = make_user("Admin", is_admin=True), make_user("Mod"), make_user("Old mod"), make_user("Member")
    db.add(StaffAccess(staff_user_id=mod.id, role="moderator", action="moderation.queue_view"))
    db.add(StaffAccess(staff_user_id=old.id, role="moderator", action="x", at=utcnow() - timedelta(days=60)))
    db.commit()
    return {"admin": admin, "mod": mod, "old": old, "member": member}


def _run(db, after=T0):
    db.commit()
    out = alerts.run(db, now=utcnow() + after)
    db.commit()  # the e-mails go out after the commit
    return out


def _told(db, user):
    return [i.title for i in db.scalars(select(NotificationItem).where(NotificationItem.user_id == user.id,
                                                                       NotificationItem.kind == alerts.KIND)
                                        .order_by(NotificationItem.created_at, NotificationItem.id))]


def _report(db, by, about, reason="spam", details=""):
    return moderation.create_report(db, by.id, "user", about.id, reason, details)


def test_nothing_waiting_says_nothing(db, staff, outbox):
    assert _run(db) == {"urgent": 0, "batch": 0, "reminder": 0} and outbox.sent == []


def test_every_kind_of_work_is_counted_without_names_or_content(db, make_user, staff, outbox):
    ann, bo = make_user("Annabel Secret"), make_user("Boris Secret")
    _report(db, ann, bo, details="he wrote terrible words")
    db.add(Appeal(action_id="a1", user_id=bo.id, text="unfair words"))
    support.create_ticket(db, ann.id, "bug", "Broken words", "the search is broken")
    support.create_ticket(db, ann.id, "privacy", "My data words", "a copy of my data", "access")
    assert _run(db)["batch"] == 1
    title = "1 new report, 1 new appeal, 1 privacy request waiting, 1 support ticket waiting"
    assert _told(db, staff["admin"]) == [title] == _told(db, staff["mod"])
    assert _told(db, staff["old"]) == [] == _told(db, staff["member"])
    assert sorted(m.to for m in outbox.sent) == ["desk@example.org", "second@example.org"]
    for m in outbox.sent:
        assert "/moderation" in m.text and "/support-queue" in m.text
        assert "Secret" not in m.text + m.subject and "words" not in m.text + m.subject
    item = db.scalars(select(NotificationItem).where(NotificationItem.user_id == staff["admin"].id)).one()
    assert item.data == {"link": "/moderation"}
    rows = db.scalars(select(SideEffect).where(SideEffect.kind == alerts.EMAIL_KIND)).all()
    assert all("@" not in str(r.payload) for r in rows)  # the address stays in the configuration


def test_later_work_waits_for_the_batch_and_is_told_once(db, make_user, staff, outbox):
    ann = make_user("Ann")
    _report(db, ann, make_user())
    _run(db)
    for _ in range(3):
        _report(db, ann, make_user())
    # created "now", told by a pass whose clock is ahead: only the batch window matters here
    db.commit()
    for r in db.scalars(select(moderation.Report).where(moderation.Report.reason == "spam")).all()[-3:]:
        r.created_at = utcnow() + timedelta(minutes=2)
    assert _run(db, timedelta(minutes=5))["batch"] == 0
    assert _run(db, timedelta(minutes=40))["batch"] == 1
    assert _run(db, timedelta(minutes=90))["batch"] == 0
    assert len(_told(db, staff["admin"])) == 2 and "3 new reports" in _told(db, staff["admin"])


@pytest.mark.parametrize("reason", ["minor", "violence", "self_harm"])
def test_urgent_reports_are_not_held_for_the_batch(db, make_user, staff, outbox, reason):
    ann = make_user("Ann")
    _report(db, ann, make_user())
    _run(db)
    rep = _report(db, ann, make_user(), reason)
    db.flush()
    rep.created_at = utcnow() + timedelta(minutes=2)
    assert _run(db, timedelta(minutes=3)) == {"urgent": 1, "batch": 0, "reminder": 0}
    assert _told(db, staff["admin"])[-1] == "Urgent: 1 report where someone may be in danger"
    assert outbox.sent[-1].subject.startswith("Agora staff: Urgent: ")
    assert _run(db, timedelta(minutes=4))["urgent"] == 0  # said once


def test_reminder_once_a_day_while_something_is_overdue(db, make_user, staff, outbox, monkeypatch):
    ann = make_user("Ann")
    t = support.create_ticket(db, ann.id, "privacy", "My data", "a copy of my data", "access")
    _run(db)
    assert _run(db, timedelta(days=24))["reminder"] == 1  # 6 days before the deadline
    assert "Reminder: 1 privacy request due within 7 days" in _told(db, staff["admin"])
    assert _run(db, timedelta(days=24, hours=5))["reminder"] == 0
    assert _run(db, timedelta(days=31))["reminder"] == 1
    assert "Reminder: 1 privacy request past its deadline" in _told(db, staff["admin"])
    support.set_status(db, t.id, "closed")
    assert _run(db, timedelta(days=33))["reminder"] == 0
    rep = _report(db, ann, make_user())
    db.flush()
    rep.created_at = utcnow() + timedelta(days=33)
    assert _run(db, timedelta(days=34, hours=2))["reminder"] == 0  # 26 hours old
    monkeypatch.setenv("AGORA_STAFF_REPORT_OVERDUE_HOURS", "24")
    assert _run(db, timedelta(days=34, hours=3))["reminder"] == 1
    moderation.assign(db, rep.id, staff["mod"].id)  # taken, not solved: still counts
    assert _run(db, timedelta(days=36))["reminder"] == 1


def test_no_addresses_means_in_app_only_and_a_failed_mail_is_retried(db, make_user, staff, outbox, monkeypatch):
    outbox.fail_with = RuntimeError("down")
    _report(db, make_user(), make_user())
    _run(db)
    rows = db.scalars(select(SideEffect).where(SideEffect.kind == alerts.EMAIL_KIND)).all()
    assert len(rows) == 2 and {r.status for r in rows} == {"pending"} and outbox.sent == []
    outbox.fail_with = None
    db.commit()
    sideeffects.run_pending(db, now=utcnow() + timedelta(hours=1))
    assert len(outbox.sent) == 2
    monkeypatch.setenv("AGORA_STAFF_ALERT_EMAILS", "")
    db.add(Ticket(user_id="u1", category="bug", subject="x", status="open", last_activity_at=utcnow() + timedelta(hours=1)))
    assert _run(db, timedelta(hours=2))["batch"] == 1
    assert len(outbox.sent) == 2 and len(_told(db, staff["admin"])) == 2


def test_the_job_runs_every_minute():
    from agora.jobs import all_jobs

    assert next(j for j in all_jobs() if j.name == "staffaudit.alerts").interval == 60
