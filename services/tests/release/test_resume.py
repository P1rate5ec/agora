"""Switching a module on after a pause (core/release_resume.py): old work is dropped or kept as the manifest says, the
jobs start quietly, and a module that cannot be prepared waits instead of flooding members."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core import groups, release, release_resume, sideeffects
from agora.core.ids import utcnow
from agora.core.models import JobRun
from agora.core.notify import notify
from agora.core.sideeffects import SideEffect
from agora.jobs import Job
from agora.modules.notifications.models import NotificationItem, PushOutbox
from agora.worker import run_pass
from tests.release.test_off_exhaustive import OFF

AWAY = timedelta(days=120)


def _on(launch, module: str) -> None:
    launch.setenv(f"AGORA_FEATURE_{module.upper()}", "ga")


def _off(launch, module: str) -> None:
    launch.delenv(f"AGORA_FEATURE_{module.upper()}")


def _row(db, module: str) -> JobRun:
    db.expire_all()
    row = db.get(JobRun, release_resume.PREFIX + module)
    db.commit()
    return row


def _telling_job(user_id: str, name: str = "favorloops.find_loops", interval: int = 86400, n: int = 1) -> Job:
    def tell(db):
        for i in range(n):
            notify(db, user_id, "favorloops.proposed", f"News {i}")

    return Job(name, tell, interval, source="favorloops.api")


def _pushes(db, user_id: str) -> int:
    n = db.query(PushOutbox).filter(PushOutbox.user_id == user_id).count()
    db.commit()
    return n


def test_the_worker_remembers_since_when_a_module_is_off(launch, db):
    now = utcnow()
    _on(launch, "favorloops")
    run_pass(now, jobs=[])
    assert _row(db, "favorloops").last_status == "on" and _row(db, "vault").last_status == "off"
    assert db.get(JobRun, release_resume.PREFIX + "profile") is None  # the core is always on
    db.commit()
    _off(launch, "favorloops")
    run_pass(now + timedelta(hours=1), jobs=[])
    run_pass(now + timedelta(hours=9), jobs=[])
    row = _row(db, "favorloops")
    assert row.last_status == "off" and release_resume.aware(row.last_finished_at) == now + timedelta(hours=1)


def test_the_first_run_of_each_job_is_quiet_and_later_ones_are_not(launch, db, make_user):
    u = make_user()
    now = utcnow()
    job = _telling_job(u.id)
    minute = _telling_job(u.id, "favorloops.minute", 60)
    run_pass(now - AWAY, jobs=[job, minute])  # off: nothing runs
    _on(launch, "favorloops")
    run_pass(now, jobs=[job, minute])
    assert _pushes(db, u.id) == 0
    assert db.query(NotificationItem).filter(NotificationItem.user_id == u.id).count() == 2  # nothing is lost
    db.commit()
    run_pass(now + timedelta(minutes=2), jobs=[job, minute])  # still catching up (jobs work in batches)
    assert _pushes(db, u.id) == 0
    run_pass(now + timedelta(minutes=30), jobs=[job, minute])
    assert _pushes(db, u.id) == 1
    run_pass(now + timedelta(days=1, minutes=1), jobs=[job, minute])
    assert _pushes(db, u.id) == 3


def test_a_job_that_first_runs_later_is_quiet_too(launch, db, make_user):
    u = make_user()
    now = utcnow()
    run_pass(now - AWAY, jobs=[])
    _on(launch, "favorloops")
    run_pass(now, jobs=[])
    run_pass(now + timedelta(hours=5), jobs=[_telling_job(u.id)])
    assert _pushes(db, u.id) == 0


def test_a_flood_does_not_light_up_the_badge(launch, db, make_user):
    u = make_user()
    now = utcnow()
    run_pass(now - AWAY, jobs=[])
    _on(launch, "favorloops")
    run_pass(now, jobs=[_telling_job(u.id, n=40)])
    items = db.query(NotificationItem).filter(NotificationItem.user_id == u.id).all()
    assert len(items) == 40 and sum(i.read_at is None for i in items) == 3


def test_a_quiet_job_says_nothing_in_a_group_chat(launch, db, chat, make_user):
    u = make_user()
    g = groups.create_group(db, "Reading", u.id)
    sideeffects.drain(db)
    db.commit()
    now = utcnow()
    job = Job("favorloops.find_loops", lambda db: groups.post_to_group(db, g.id, "Next meeting"), 60, source="favorloops.api")

    def said() -> int:
        return sum(c[0] == "send_channel_message" for c in chat.calls)

    run_pass(now - AWAY, jobs=[job])
    _on(launch, "favorloops")
    before = said()
    run_pass(now, jobs=[job])
    assert said() == before
    run_pass(now + timedelta(minutes=30), jobs=[job])
    assert said() == before + 1


def test_security_notices_are_never_quiet(launch, db, make_user):
    from agora.modules.notifications import service

    u = make_user()
    service.deliver(db, u.id, "security.new_device", "New sign-in", quiet=True)
    assert db.query(PushOutbox).filter(PushOutbox.user_id == u.id).count() == 1


def test_what_members_do_themselves_notifies_as_always(launch, db, make_user):
    u = make_user()
    now = utcnow()
    run_pass(now - AWAY, jobs=[])
    _on(launch, "favorloops")
    run_pass(now, jobs=[])
    notify(db, u.id, "favorloops.proposed", "Somebody asked you")  # from a route: its session is not a job's
    db.commit()
    assert _pushes(db, u.id) == 1


def test_old_unread_notifications_come_back_as_read(launch, db, make_user):
    u = make_user()
    now = utcnow()
    for kind, age in (("favorloops.proposed", 100), ("favorloops.proposed", 0), ("questions.answered", 100)):
        db.add(NotificationItem(user_id=u.id, kind=kind, title=f"{kind} {age}", body="", data={}, created_at=now - timedelta(days=age)))
    db.commit()
    run_pass(now - AWAY, jobs=[])
    _on(launch, "favorloops")
    run_pass(now, jobs=[])
    db.expire_all()
    read = {i.title: i.read_at is not None for i in db.query(NotificationItem)}
    assert read == {"favorloops.proposed 100": True, "favorloops.proposed 0": False, "questions.answered 100": False}


def test_held_work_is_dropped_or_kept_as_the_manifest_says(launch, db, monkeypatch):
    ran: list[str] = []
    for kind in ("bots.post", "bots.retire"):
        fn = sideeffects._handlers[kind]

        def fake(db, payload, kind=kind):
            ran.append(f"{kind} {payload['n']}")

        fake.__module__ = fn.__module__
        monkeypatch.setitem(sideeffects._handlers, kind, fake)
    now = utcnow()
    run_pass(now - AWAY, jobs=[])
    for kind in ("bots.post", "bots.retire"):
        for n, age in (("old", 100), ("new", 0)):
            sideeffects.enqueue(db, kind, {"n": n}, key=f"{kind}{n}")
            db.query(SideEffect).filter(SideEffect.key == f"{kind}{n}").update({"created_at": now - timedelta(days=age)})
    db.commit()
    assert ran == []  # held
    _on(launch, "bots")
    from agora.jobs import all_jobs

    run_pass(now + timedelta(hours=1), jobs=[j for j in all_jobs() if j.name == "core.run_side_effects"])
    assert sorted(ran) == ["bots.post new", "bots.retire new", "bots.retire old"]
    db.expire_all()
    row = db.query(SideEffect).filter(SideEffect.key == "bots.postold").one()
    assert row.status == "done" and "module was off" in row.last_error and row.payload == {}


def test_every_kind_of_waiting_work_is_classified():
    """A new side effect of a switchable module needs a decision: may it still go out months later?"""
    for module in OFF:
        listed = release.manifest_entry(module).get("late_side_effects", {})
        assert sorted(listed) == sideeffects.kinds_of(module), module
    for module in ("escrow", "payments"):
        assert set(release.manifest_entry(module)["late_side_effects"].values()) == {"keep"}  # money is never dropped


def test_a_module_that_cannot_be_prepared_waits_and_is_tried_again(launch, db, monkeypatch, make_user):
    u = make_user()
    now = utcnow()
    job = _telling_job(u.id)
    other = Job("frontdesk.x", lambda db: None, 60, source="frontdesk.api")
    run_pass(now - AWAY, jobs=[])
    _on(launch, "favorloops")
    _on(launch, "frontdesk")
    real = release_resume.resume
    monkeypatch.setattr(release_resume, "resume",
                        lambda db, m, since, at: 1 / 0 if m == "favorloops" else real(db, m, since, at))
    out = run_pass(now, jobs=[job, other])
    assert out == {"favorloops.find_loops": "disabled", "frontdesk.x": "ok"}
    from agora.modules.favorloops import service

    assert not release.callable_running(service.find_loops)  # its side effects wait as well
    monkeypatch.setattr(release_resume, "resume", real)
    assert run_pass(now + timedelta(minutes=1), jobs=[job])["favorloops.find_loops"] == "ok"
    assert release.callable_running(service.find_loops) and _pushes(db, u.id) == 0


def test_a_short_worker_stop_is_not_a_pause_of_the_module(launch, db, make_user):
    u = make_user()
    now = utcnow()
    _on(launch, "favorloops")
    job = _telling_job(u.id)
    run_pass(now - timedelta(days=9), jobs=[job])
    run_pass(now, jobs=[job])
    assert _pushes(db, u.id) == 2


def test_a_server_that_never_kept_these_rows_sees_the_pause_in_the_job_history(launch, db, make_user):
    u = make_user()
    now = utcnow()
    db.add(JobRun(name="favorloops.find_loops", last_started_at=now - AWAY, last_status="ok"))
    db.commit()
    _on(launch, "favorloops")
    run_pass(now, jobs=[_telling_job(u.id)])
    assert _pushes(db, u.id) == 0


@pytest.mark.parametrize("entry", [{"channel": "off", "chanel": "x"}, {"channel": "off", "flag": "VAULT"},
                                   {"channel": "off", "late_side_effects": {"a": "maybe"}}, {"channel": "off", "env": ["X"]}])
def test_a_wrong_manifest_entry_is_refused(launch, tmp_path, entry):
    import json

    p = tmp_path / "m.json"
    p.write_text(json.dumps({"modules": {"vault": entry}}))
    launch.setenv("AGORA_RELEASE_MANIFEST", str(p))
    release.reload()
    assert release.problems()
