"""False release and false non-release: the watcher's rules (watch.py)."""
from datetime import timedelta

import pytest
from sqlalchemy.exc import OperationalError

from agora.core import events, groups
from agora.core.ids import utcnow
from agora.modules.ifwevanish import release, service, watch
from tests.ifwevanish.helpers import notices, run_worker, world


def test_reminders_then_trigger_then_window_then_agents(db, make_user):
    w = world(db, make_user)
    t0 = utcnow()
    assert run_worker(db, t0, 29) == []
    assert w.d.state == "active"
    assert len(notices(db, w.admin, "ifwevanish.check_in")) == 4  # 14, 7, 3 and 1 day before
    assert len(notices(db, w.member, "ifwevanish.check_in")) == 2  # the last ones reach everyone in the group
    assert run_worker(db, t0 + timedelta(days=29.5), 1.5) == ["missed_heartbeat"]
    assert w.d.state == "release_pending"
    for u in (w.admin, w.admin2, w.member):
        assert notices(db, u, "ifwevanish.release_started")
    assert run_worker(db, t0 + timedelta(days=31.5), 12) == []
    assert run_worker(db, t0 + timedelta(days=44), 2) == ["releasable"]
    assert notices(db, w.a1, "ifwevanish.decide")


def test_a_personal_deposit_is_not_called_a_group(db, make_user):
    from sqlalchemy import select

    from agora.modules.notifications.models import NotificationItem

    w = world(db, make_user, group_id=None)
    run_worker(db, utcnow(), 45)
    said = [f"{n.title} {n.body}" for n in db.execute(select(NotificationItem).where(
        NotificationItem.user_id == w.admin.id, NotificationItem.kind.startswith("ifwevanish"))).scalars()]
    assert any("you are still here" in s for s in said) and not any("your group" in s for s in said)


def test_running_the_job_twice_changes_nothing(db, make_user):
    w = world(db, make_user)
    at = utcnow() + timedelta(hours=12)
    watch.check_heartbeats(db, at)
    before = len(notices(db, w.admin))
    assert watch.check_heartbeats(db, at) == [] and len(notices(db, w.admin)) == before


def test_a_worker_that_was_down_warns_first_and_waits(db, make_user):
    w = world(db, make_user)
    late = utcnow() + timedelta(days=60)  # no run for two months
    assert watch.check_heartbeats(db, late) == [] and w.d.state == "active"
    assert notices(db, w.member, "ifwevanish.check_in")
    assert run_worker(db, late, 2.5) == []
    assert run_worker(db, late + timedelta(days=3), 1) == ["missed_heartbeat"]


def test_a_worker_gap_during_the_window_extends_it(db, make_user):
    w = world(db, make_user)
    t0 = utcnow()
    run_worker(db, t0, 30.5)
    assert w.d.state == "release_pending"
    late = t0 + timedelta(days=80)
    assert watch.check_heartbeats(db, late) == []
    assert w.d.state == "release_pending" and service.aware(w.d.challenge_until) >= late + watch.HOLD
    assert run_worker(db, late, 4) == ["releasable"]


def test_a_clock_that_jumps_ahead_and_back_releases_nothing(db, make_user):
    w = world(db, make_user)
    t0 = utcnow()
    run_worker(db, t0, 20)
    assert watch.check_heartbeats(db, t0 + timedelta(days=400)) == []
    assert w.d.state == "active"
    now = t0 + timedelta(days=20.5)
    assert watch.check_heartbeats(db, now) == []
    assert service.aware(w.d.hold_until) <= now + watch.HOLD  # the wrong clock's hold did not stick
    assert run_worker(db, now, 9) == [] and w.d.state == "active"
    assert run_worker(db, now + timedelta(days=9.5), 2) == ["missed_heartbeat"]  # and the real deadline still counts


def test_a_check_in_from_a_wrong_future_clock_does_not_block_release_for_ever(db, make_user):
    w = world(db, make_user)
    t0 = utcnow()
    w.d.last_heartbeat_at = w.d.last_checked_at = t0 + timedelta(days=5000)
    db.commit()
    watch.check_heartbeats(db, t0)
    assert service.aware(w.d.last_heartbeat_at) <= t0


def test_no_step_while_notices_fail(db, make_user, monkeypatch):
    w = world(db, make_user)
    t0 = utcnow()

    def broken(db_, payload):
        raise RuntimeError("push store down")

    monkeypatch.setitem(events._handlers, "notify", [broken])
    assert run_worker(db, t0, 45) == []
    assert w.d.state == "active" and w.d.warned_at is None
    monkeypatch.undo()
    monkeypatch.setenv("AGORA_FLAG_IFWEVANISH", "1")
    assert run_worker(db, t0 + timedelta(days=45.5), 2.5) == []
    assert notices(db, w.admin, "ifwevanish.check_in")
    assert run_worker(db, t0 + timedelta(days=48.5), 1) == ["missed_heartbeat"]


def test_nothing_runs_while_the_flag_is_off_and_nobody_can_check_in(db, make_user, monkeypatch):
    w = world(db, make_user)
    t0 = utcnow()
    monkeypatch.setenv("AGORA_FLAG_IFWEVANISH", "0")
    assert run_worker(db, t0, 100, 24) == [] and w.d.state == "active"
    monkeypatch.setenv("AGORA_FLAG_IFWEVANISH", "1")
    assert watch.check_heartbeats(db, t0 + timedelta(days=101)) == [] and w.d.state == "active"


def test_one_broken_deposit_does_not_stop_the_others(db, make_user, monkeypatch):
    w = world(db, make_user)
    first = w.d
    second = service.create_deposit(db, w.admin.id, "Second", "b" * 64, service.Protection(key_b64="S" * 44),
                                    [a.id for a in w.agents], 2, ciphertext_location={"uri": "https://example.org/2"},
                                    recipients=[{"user_id": w.cust.id}])
    db.commit()
    real = watch.tick

    def tick(db_, d, now):
        if d.id == first.id:
            raise OperationalError("x", {}, Exception("boom"))
        return real(db_, d, now)

    monkeypatch.setattr(watch, "tick", tick)
    run_worker(db, utcnow(), 31)
    assert first.state == "active" and second.state == "release_pending"


def test_a_group_with_nobody_left_is_gone(db, make_user):
    w = world(db, make_user)
    for u in (w.admin, w.admin2, w.member):
        groups.remove_member(db, w.group.id, u.id)
    db.commit()
    assert run_worker(db, utcnow(), 46) == ["missed_heartbeat", "releasable"]


def test_banned_people_cannot_check_in_so_silence_waits(db, make_user):
    w = world(db, make_user)
    for u in (w.admin, w.admin2, w.member):
        u.status = "banned"
    db.commit()
    t0 = utcnow()
    assert run_worker(db, t0, 60) == [] and w.d.state == "active"
    release.declare_dissolution(db, w.d.id, w.a1.id, "the lab closed")  # a person can still say so
    assert w.d.state == "release_pending"


def test_the_depositor_hears_when_too_few_agents_are_left(db, make_user):
    w = world(db, make_user, "threshold")
    t0 = utcnow()
    watch.check_heartbeats(db, t0)
    assert not notices(db, w.admin, "ifwevanish.needs_care")
    w.a1.status = "banned"
    db.commit()
    watch.check_heartbeats(db, t0 + timedelta(hours=1))
    assert w.d.health == "thin" and len(notices(db, w.admin, "ifwevanish.needs_care")) == 1
    from tests.ifwevanish.helpers import give_key

    give_key(db, w.a2)  # a new vault key cannot open the old key piece
    watch.check_heartbeats(db, t0 + timedelta(hours=2))
    watch.check_heartbeats(db, t0 + timedelta(hours=3))
    assert w.d.health == "broken" and len(notices(db, w.admin, "ifwevanish.needs_care")) == 2


def test_an_undecided_breach_lapses(db, make_user):
    w = world(db, make_user)
    release.declare_breach(db, w.d.id, w.arb.id, "support unmet for 90 days")
    db.commit()
    t0 = utcnow()
    assert run_worker(db, t0, 15) == ["releasable"]
    for i in range(1, 100, 10):
        service.heartbeat(db, w.d.id, w.member.id)  # recorded, but does not answer a breach
        w.d.last_heartbeat_at = t0 + timedelta(days=15 + i)
    out = run_worker(db, t0 + timedelta(days=15.5), 92)
    assert out == ["breach_lapsed"] and w.d.state == "active"


@pytest.mark.parametrize("days", [1, 2])
def test_old_deposits_with_very_short_periods_still_get_a_full_notice(db, make_user, days):
    w = world(db, make_user)
    w.d.heartbeat_days = w.d.challenge_days = days
    db.commit()
    t0 = utcnow()
    assert run_worker(db, t0, 2.5) == []
    out = run_worker(db, t0 + timedelta(days=3), 2)
    assert out[0] == "missed_heartbeat"
    assert "releasable" not in out


def test_switched_on_after_a_long_pause_starts_a_full_new_period(db, make_user):
    """The first notices after a pause are quiet (core/release_resume.py): they must not count as the warning."""
    from agora.modules.ifwevanish import api

    w = world(db, make_user)
    t0 = utcnow()
    run_worker(db, t0, 25)
    back = t0 + timedelta(days=150)
    before = len(notices(db, w.admin))
    api.on_switched_on(db, t0 + timedelta(days=25), back)
    assert watch.check_heartbeats(db, back) == [] and len(notices(db, w.admin)) == before  # nothing is due yet
    assert run_worker(db, back, 29) == [] and w.d.state == "active"
    assert run_worker(db, back + timedelta(days=29.5), 1.5) == ["missed_heartbeat"]
    again = back + timedelta(days=200)  # off once more, now while the waiting period runs
    api.on_switched_on(db, back + timedelta(days=32), again)
    assert run_worker(db, again, w.d.challenge_days - 1) == [] and w.d.state == "release_pending"
