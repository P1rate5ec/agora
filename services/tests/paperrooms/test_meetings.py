"""Journal clubs as members use them: my clubs, setting, moving and cancelling meetings, fair times across time zones
and clock changes, reminders, who may do what."""
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from agora.core import groups
from agora.core.ids import utcnow
from agora.modules.paperrooms import clubs, meeting, resolver, scheduler, sessions, slots
from agora.modules.paperrooms.models import ClubPaper, ClubSession, JournalClub
from tests.conftest import auth

URL = "/v1/paperrooms/clubs"
NY, LON, SYD, KOL = (ZoneInfo(z) for z in ("America/New_York", "Europe/London", "Australia/Sydney", "Asia/Kolkata"))


@pytest.fixture(autouse=True)
def fake_resolver():
    resolver.set_resolver(resolver.FakePaperResolver({"10.1234/a": {"title": "Paper A", "doi": "10.1234/a"}}))
    yield
    resolver.set_resolver(None)


@pytest.fixture
def told(monkeypatch):
    out = []
    monkeypatch.setattr(sessions, "notify", lambda db, uid, kind, title, body="", data=None: out.append((uid, kind, title, body, data)))
    return out


@pytest.fixture
def world(db, make_user):
    a, b, out = make_user("Ada"), make_user("Bo"), make_user("Out")
    g = groups.create_group(db, "Lab", a.id, member_ids=[b.id])
    club = clubs.create_club(db, a.id, g.id, "Friday papers")
    db.commit()
    return a, b, out, g, club


def soon(**kw) -> datetime:
    return (utcnow() + timedelta(**kw)).replace(second=0, microsecond=0)


# ---------------------------------------------------------------- time zones and clock changes
@pytest.mark.parametrize("zone,start,want", [
    (NY, "2026-03-03T15:00", "2026-03-10T14:00"),   # 10:00 EST -> 10:00 EDT
    (NY, "2026-10-28T14:00", "2026-11-04T15:00"),   # 10:00 EDT -> 10:00 EST
    (LON, "2026-03-24T09:00", "2026-03-31T08:00"),  # 09:00 GMT -> 09:00 BST
    (SYD, "2026-09-29T00:00", "2026-10-05T23:00"),  # southern spring: 10:00 AEST -> 10:00 AEDT
    (KOL, "2026-03-03T04:30", "2026-03-10T04:30"),  # no clock change, half-hour offset
])
def test_every_week_at_the_same_clock_time(zone, start, want):
    got = slots.add_interval(datetime.fromisoformat(start).replace(tzinfo=UTC), "weekly", zone)
    assert got == datetime.fromisoformat(want).replace(tzinfo=UTC)


def test_a_clock_time_that_does_not_exist_moves_to_the_next_hour():
    before = datetime(2026, 3, 1, 2, 30, tzinfo=NY)  # 02:30 does not exist in New York on 8 March 2026
    assert slots.add_interval(before, "weekly", NY).astimezone(NY).strftime("%d %H:%M") == "08 03:30"


def test_a_meeting_across_a_clock_change_is_measured_in_real_minutes():
    # 01:30 EST for 90 minutes on the night clocks go forward ends at 04:00 EDT
    s = datetime(2026, 3, 8, 6, 30, tzinfo=UTC)
    assert slots.in_waking_hours(s, 90, NY, 1, 4) and not slots.in_waking_hours(s, 90, NY, 1, 3)


def test_midnight_is_the_end_of_the_day():
    s = datetime(2026, 6, 1, 23, 0, tzinfo=UTC)
    assert slots.in_waking_hours(s, 60, UTC, 8, 24) and not slots.in_waking_hours(s, 90, UTC, 8, 24)


def test_the_overlap_moves_when_only_one_side_changes_its_clocks():
    """Between 8 and 29 March 2026 New York is 4 hours behind London, otherwise 5."""
    zones = {"n": NY, "l": LON}

    def last_shared(day):
        fits = [s.start for s in slots.slots(zones, datetime(2026, 3, day, tzinfo=UTC), 1, 60, 9, 17, {}) if len(s.fit) == 2]
        return fits[0].hour, fits[-1].hour

    assert last_shared(3) == (14, 16) and last_shared(17) == (13, 16)


def test_no_shared_hours_rotates_the_burden():
    zones = {"n": NY, "s": SYD}
    burden, seen = {}, []
    for week in range(6):
        _, fit, missed = slots.pick_slot(zones, datetime(2026, 6, 1, tzinfo=UTC) + timedelta(days=7 * week), 3, 120, 9, 17, burden)
        seen.append(tuple(fit))
        for u in missed:
            burden[u] = burden.get(u, 0) + 1
    assert {f for s in seen for f in s} == {"n", "s"}  # nobody is always the one left out


def test_a_first_meeting_prefers_a_weekday_but_a_weekend_club_stays():
    friday_evening = datetime(2026, 6, 5, 21, 30, tzinfo=UTC)
    assert slots.pick_slot({"u": UTC}, friday_evening, 4, 60, 9, 17, {}, weekdays_first=True)[0].weekday() == 0
    saturday = datetime(2026, 6, 6, 10, 15, tzinfo=UTC)
    assert slots.pick_slot({"u": UTC}, saturday, 4, 60, 9, 17, {})[0] == saturday


def test_automatic_meetings_keep_their_clock_time_over_a_change(db, make_user, monkeypatch):
    a = make_user()
    monkeypatch.setattr("agora.modules.profile.api.get_profile", lambda db, uid: {"timezone": "America/New_York"})
    g = groups.create_group(db, "Lab", a.id)
    club = clubs.create_club(db, a.id, g.id, "JC", auto_schedule=True, start_after=datetime(2027, 3, 3, 15, 0, tzinfo=UTC))
    assert club.timezone == "America/New_York"
    scheduler.schedule_due_sessions(db, datetime(2027, 3, 1, 12, 0, tzinfo=UTC))
    scheduler.schedule_due_sessions(db, datetime(2027, 3, 3, 17, 0, tzinfo=UTC))
    scheduler.schedule_due_sessions(db, datetime(2027, 3, 10, 17, 0, tzinfo=UTC))
    clock = [slots.aware(s.start_at).astimezone(NY).strftime("%d %H:%M") for s in db.query(ClubSession).order_by(ClubSession.start_at)]
    assert clock == ["03 10:00", "10 10:00", "17 10:00"]  # 14 March 2027: clocks go forward


def _auto(db, make_user, start, **kw):
    a = make_user()
    g = groups.create_group(db, "Lab", a.id)
    return a, clubs.create_club(db, a.id, g.id, "JC", auto_schedule=True, start_after=start, **kw)


def _starts(db, club):
    return [slots.aware(s.start_at) for s in db.query(ClubSession).filter_by(club_id=club.id).order_by(ClubSession.start_at)]


def test_a_cancelled_automatic_meeting_does_not_come_back(client, db, make_user):
    a, club = _auto(db, make_user, datetime(2027, 3, 3, 15, 0, tzinfo=UTC))
    now = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
    scheduler.schedule_due_sessions(db, now)
    [s] = db.query(ClubSession).all()
    first = slots.aware(s.start_at)
    db.commit()
    assert client.post(f"{URL}/sessions/{s.id}/cancel", headers=auth(a)).status_code == 200
    for minutes in (15, 30, 60 * 24):
        scheduler.schedule_due_sessions(db, now + timedelta(minutes=minutes))
    scheduler.schedule_due_sessions(db, first + timedelta(hours=2))
    assert _starts(db, club) == [first, first + timedelta(days=7)]
    s2 = db.query(ClubSession).filter_by(status="scheduled").one()
    db.commit()
    client.post(f"{URL}/sessions/{s2.id}/cancel", headers=auth(a))  # and again, two in a row
    scheduler.schedule_due_sessions(db, first + timedelta(days=1))
    assert len(_starts(db, club)) == 2
    scheduler.schedule_due_sessions(db, first + timedelta(days=8))
    assert _starts(db, club)[-1] == first + timedelta(days=14)


def test_an_organiser_who_cancelled_can_still_ask_for_a_time_in_the_same_week(db, make_user):
    _a, club = _auto(db, make_user, datetime(2027, 3, 3, 15, 0, tzinfo=UTC))
    now = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
    scheduler.schedule_due_sessions(db, now)
    db.query(ClubSession).one().status = "cancelled"
    db.flush()
    assert slots.aware(scheduler.schedule_next(db, club, now).start_at) == datetime(2027, 3, 3, 15, 0, tzinfo=UTC)


def test_distant_zones_do_not_push_the_club_through_the_week(db, make_user, monkeypatch):
    a, b, c = make_user(), make_user(), make_user()
    zones = {a.id: "America/New_York", b.id: "Australia/Sydney", c.id: "Europe/London"}
    monkeypatch.setattr("agora.modules.profile.api.get_profile", lambda db, uid: {"timezone": zones[uid]})
    g = groups.create_group(db, "Lab", a.id, member_ids=[b.id, c.id])
    start = datetime(2027, 1, 4, 15, 0, tzinfo=UTC)
    club = clubs.create_club(db, a.id, g.id, "JC", auto_schedule=True, start_after=start, window_days=3)
    now = start - timedelta(days=2)
    for _ in range(12):
        scheduler.schedule_due_sessions(db, now)
        now = _starts(db, club)[-1] + timedelta(hours=3)
    got = _starts(db, club)
    assert len(got) == 12
    for i, t in enumerate(got):
        assert timedelta(0) <= t - (got[0] + timedelta(days=7 * i)) + timedelta(hours=1) < timedelta(days=club.window_days, hours=1), (i, t)


def test_a_monthly_club_on_the_31st_comes_back_to_the_31st(db, make_user):
    _a, club = _auto(db, make_user, datetime(2027, 1, 31, 10, 0, tzinfo=UTC), cadence="monthly", window_days=1)
    s = scheduler.schedule_next(db, club, datetime(2027, 1, 30, tzinfo=UTC))
    s.start_at, s.end_at = datetime(2027, 1, 31, 10, 0, tzinfo=UTC), datetime(2027, 1, 31, 11, 0, tzinfo=UTC)
    db.flush()
    days = []
    for _ in range(4):
        base, _follows = scheduler.next_base(db, club, slots.aware(s.start_at) + timedelta(days=1))
        days.append(base.date().isoformat())
        s = ClubSession(club_id=club.id, group_id=club.group_id, start_at=base, end_at=base + timedelta(hours=1), jitsi_url="")
        db.add(s)
        db.flush()
    assert days == ["2027-02-28", "2027-03-31", "2027-04-30", "2027-05-31"]


def test_a_club_paused_for_months_does_not_plan_in_the_past(db, world):
    club = world[4]
    old = datetime(2026, 1, 7, 15, 0, tzinfo=UTC)
    db.add(ClubSession(club_id=club.id, group_id=club.group_id, start_at=old, end_at=old + timedelta(hours=1), jitsi_url="", status="done"))
    db.flush()
    now = datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    base, follows = scheduler.next_base(db, club, now)
    assert follows and base > now and base - now < timedelta(days=7) and (base.weekday(), base.hour) == (2, 15)


# ---------------------------------------------------------------- my clubs
def test_i_can_find_my_clubs_without_an_id(client, world):
    a, b, out, g, club = world
    [row] = client.get(URL, headers=auth(b)).json()["clubs"]
    assert (row["id"], row["name"], row["group_name"], row["next"], row["is_organiser"]) == (club.id, "Friday papers", "Lab", None, False)
    assert client.get(URL, headers=auth(out)).json() == {"clubs": [], "more": False}
    assert client.get(URL, params={"group_id": g.id}, headers=auth(out)).json()["clubs"] == []
    client.post(f"{URL}/{club.id}/sessions", json={"start_at": soon(days=2).isoformat()}, headers=auth(a))
    assert client.get(URL, headers=auth(a)).json()["clubs"][0]["next"]["start_at"]


# ---------------------------------------------------------------- manual times first
def test_organiser_sets_moves_and_cancels_a_meeting(client, db, world, told):
    a, b, _out, _g, club = world
    pid = client.post(f"{URL}/{club.id}/papers", json={"identifier": "10.1234/a"}, headers=auth(b)).json()["id"]
    when = soon(days=3)
    r = client.post(f"{URL}/{club.id}/sessions", json={"start_at": when.isoformat()}, headers=auth(a))
    assert r.status_code == 201, r.text
    sid = r.json()["session_id"]
    view = client.get(f"{URL}/{club.id}", headers=auth(b)).json()
    [s] = view["sessions"]
    assert datetime.fromisoformat(s["start_at"]) == when and s["paper"]["title"] == "Paper A" and s["chosen_by"] == "organiser"
    assert s["people"] == 2 and "fit_user_ids" not in s and view["queue"] == []
    assert {(t[0], t[1]) for t in told} == {(a.id, "club_session_scheduled"), (b.id, "club_session_scheduled")}
    assert all(t[3] == "" and "Paper A" not in t[2] and t[4]["link"] == f"/paper-rooms/clubs/{club.id}" for t in told)
    # overlapping, past and far-away times
    for bad, code in ((when + timedelta(minutes=30), 409), (utcnow() - timedelta(hours=1), 400), (soon(days=500), 400)):
        assert client.post(f"{URL}/{club.id}/sessions", json={"start_at": bad.isoformat()}, headers=auth(a)).status_code == code
    # move
    told.clear()
    later = when + timedelta(hours=5)
    assert client.patch(f"{URL}/sessions/{sid}", json={"start_at": later.isoformat()}, headers=auth(a)).status_code == 200
    assert {t[1] for t in told} == {"club_session_moved"} and len(told) == 2
    told.clear()
    client.patch(f"{URL}/sessions/{sid}", json={"start_at": later.isoformat()}, headers=auth(a))
    assert told == []  # nothing changed, nobody is told
    # cancel gives the paper back
    assert client.post(f"{URL}/sessions/{sid}/cancel", headers=auth(a)).json() == {"cancelled": True}
    assert client.post(f"{URL}/sessions/{sid}/cancel", headers=auth(a)).status_code == 409
    assert db.get(ClubPaper, pid).status == "queued" and meeting._meeting_access(db, sid, a.id) is None
    db.refresh(club)
    assert club.burden == {}


def test_only_organisers_change_meetings_and_strangers_see_nothing(client, world, make_user):
    a, b, out, _g, club = world
    sid = client.post(f"{URL}/{club.id}/sessions", json={"start_at": soon(days=3).isoformat()}, headers=auth(a)).json()["session_id"]
    calls = [("patch", f"/sessions/{sid}", {"start_at": soon(days=4).isoformat()}), ("post", f"/sessions/{sid}/cancel", {}),
             ("post", f"/{club.id}/sessions", {"start_at": soon(days=9).isoformat()}), ("post", f"/{club.id}/schedule", {}),
             ("patch", f"/{club.id}", {"name": "Mine now"})]
    for method, path, body in calls:
        assert getattr(client, method)(URL + path, json=body, headers=auth(b)).status_code == 403, path
        r = getattr(client, method)(URL + path, json=body, headers=auth(out))
        fake = getattr(client, method)(URL + path.replace(sid, "nope").replace(club.id, "nope"), json=body, headers=auth(out))
        assert (r.status_code, r.json()) == (fake.status_code, fake.json()) and r.status_code == 404, path
    for path in (f"/{club.id}/times", f"/{club.id}"):
        assert client.get(URL + path, headers=auth(out)).status_code == 404
        assert client.get(URL + path, headers=auth(b)).status_code == 200
    robot = make_user(is_agent=True)
    groups_admin = client.post(f"{URL}/{club.id}/schedule", headers=auth(robot))
    assert groups_admin.status_code == 403


def test_agora_picks_a_time_once(client, world):
    a, b, _out, _g, club = world
    first = client.post(f"{URL}/{club.id}/schedule", headers=auth(a))
    assert first.status_code == 200 and first.json()["session_id"]
    assert client.post(f"{URL}/{club.id}/schedule", headers=auth(a)).status_code == 409
    times = client.get(f"{URL}/{club.id}/times", headers=auth(b)).json()["times"]
    assert times and set(times[0]) == {"start_at", "suits", "people", "suits_me"} and times[0]["suits"] == 2


def test_choosing_another_paper(client, db, world):
    a, b, _out, _g, club = world
    p1 = client.post(f"{URL}/{club.id}/papers", json={"identifier": "10.1234/a"}, headers=auth(b)).json()["id"]
    p2 = client.post(f"{URL}/{club.id}/papers", json={"details": {"title": "By hand", "authors": []}}, headers=auth(b)).json()["id"]
    sid = client.post(f"{URL}/{club.id}/sessions", json={"start_at": soon(days=3).isoformat(), "paper_id": p2},
                      headers=auth(a)).json()["session_id"]
    assert db.get(ClubSession, sid).paper_id == p2
    assert client.post(f"{URL}/papers/{p2}/vote", headers=auth(b)).status_code == 409  # already set
    assert client.delete(f"{URL}/papers/{p2}", headers=auth(b)).status_code == 409
    assert client.patch(f"{URL}/sessions/{sid}", json={"paper_id": p1}, headers=auth(a)).status_code == 200
    assert client.patch(f"{URL}/sessions/{sid}", json={"paper_id": "nope"}, headers=auth(a)).status_code == 400
    db.expire_all()
    assert db.get(ClubPaper, p1).status == "chosen" and db.get(ClubPaper, p2).status == "queued"


def test_votes_and_removal(client, world, make_user):
    a, b, out, _g, club = world
    pid = client.post(f"{URL}/{club.id}/papers", json={"identifier": "10.1234/a"}, headers=auth(b)).json()["id"]
    assert client.post(f"{URL}/papers/{pid}/vote", headers=auth(a)).json() == {"votes": 1}
    assert client.post(f"{URL}/papers/{pid}/vote", headers=auth(a)).json() == {"votes": 1}
    [row] = client.get(f"{URL}/{club.id}", headers=auth(a)).json()["queue"]
    assert row["voted"] and row["votes"] == 1 and row["by"] == "Bo" and row["can_remove"]
    assert client.get(f"{URL}/{club.id}", headers=auth(b)).json()["queue"][0]["voted"] is False
    assert client.delete(f"{URL}/papers/{pid}/vote", headers=auth(a)).json() == {"votes": 0}
    assert client.delete(f"{URL}/papers/{pid}", headers=auth(out)).status_code == 404
    assert client.delete(f"{URL}/papers/{pid}", headers=auth(a)).status_code == 200
    assert client.get(f"{URL}/{club.id}", headers=auth(a)).json()["queue"] == []


# ---------------------------------------------------------------- the job
def test_manual_clubs_are_never_planned_by_the_job_but_get_reminders(db, world, told):
    a, b, _out, _g, club = world
    now = utcnow()
    assert scheduler.schedule_due_sessions(db, now) == {"scheduled": 0, "reminders": 0, "closed": 0}
    sess = sessions.set_meeting(db, club.id, a.id, now + timedelta(days=2), now=now)
    from agora.modules.paperrooms.service import set_pref

    set_pref(db, b.id, sessions.MUTE, club.id, True)
    told.clear()
    late = slots.aware(sess.start_at)
    assert scheduler.schedule_due_sessions(db, late - timedelta(hours=23))["reminders"] == 1  # b turned reminders off
    assert scheduler.schedule_due_sessions(db, late - timedelta(hours=22))["reminders"] == 0
    assert scheduler.schedule_due_sessions(db, late - timedelta(minutes=50))["reminders"] == 1
    assert [t[0] for t in told] == [a.id, a.id]
    assert scheduler.schedule_due_sessions(db, late + timedelta(hours=2)) == {"scheduled": 0, "reminders": 0, "closed": 1}


def test_closed_accounts_and_archived_groups_are_left_alone(db, world, told):
    a, b, _out, g, club = world
    club.auto_schedule = True
    now = utcnow()
    sess = sessions.set_meeting(db, club.id, a.id, now + timedelta(hours=30), now=now)
    b.status = "banned"
    db.flush()
    told.clear()
    late = slots.aware(sess.start_at)
    assert scheduler.schedule_due_sessions(db, late - timedelta(hours=20))["reminders"] == 1
    assert {t[0] for t in told} == {a.id}
    g.status = "archived"
    db.flush()
    assert scheduler.schedule_due_sessions(db, late - timedelta(minutes=30))["reminders"] == 0
    assert scheduler.schedule_due_sessions(db, late + timedelta(hours=3)) == {"scheduled": 0, "reminders": 0, "closed": 1}


def test_ending_a_club_cancels_what_was_planned_and_it_can_start_again(client, db, world, told):
    a, b, _out, _g, club = world
    client.post(f"{URL}/{club.id}/sessions", json={"start_at": soon(days=3).isoformat()}, headers=auth(a))
    told.clear()
    r = client.patch(f"{URL}/{club.id}", json={"active": False}, headers=auth(a)).json()
    assert r["active"] is False and r["sessions"] == [] and {t[1] for t in told} == {"club_session_cancelled"}
    assert client.post(f"{URL}/{club.id}/sessions", json={"start_at": soon(days=3).isoformat()}, headers=auth(a)).status_code == 409
    assert client.post(f"{URL}/{club.id}/papers", json={"identifier": "10.1234/a"}, headers=auth(b)).status_code == 409
    assert client.patch(f"{URL}/{club.id}", json={"active": True, "timezone": "Mars/Base"}, headers=auth(a)).status_code == 400
    assert client.patch(f"{URL}/{club.id}", json={"active": True, "timezone": "Asia/Tokyo"}, headers=auth(a)).json()["active"]


def test_one_broken_club_does_not_stop_the_others(db, world, monkeypatch, told):
    a, _b, _out, g, club = world
    club.auto_schedule = True
    other = clubs.create_club(db, a.id, g.id, "Other", auto_schedule=True)
    real = scheduler.schedule_next

    def flaky(db_, c, now, **kw):
        if c.id == club.id:
            raise RuntimeError("boom")
        return real(db_, c, now, **kw)

    monkeypatch.setattr(scheduler, "schedule_next", flaky)
    assert scheduler.schedule_due_sessions(db, utcnow())["scheduled"] == 1
    assert db.query(ClubSession).one().club_id == other.id


def test_the_job_is_registered_and_off_while_the_feature_is_off(monkeypatch):
    from agora.core import release
    from agora.jobs import all_jobs

    [job] = [j for j in all_jobs() if j.name == "paperrooms.schedule_due_sessions"]
    assert job.available and job.interval == 900 and release.job_allowed(job)
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "launch")
    release.reload()
    try:
        assert not release.job_allowed(job)
    finally:
        monkeypatch.undo()
        release.reload()


def test_reminder_switch_is_personal(client, world):
    a, b, out, _g, club = world
    assert client.put(f"{URL}/{club.id}/reminders", json={"muted": True}, headers=auth(b)).json() == {"muted": True}
    assert client.get(f"{URL}/{club.id}", headers=auth(b)).json()["reminders_muted"] is True
    assert client.get(f"{URL}/{club.id}", headers=auth(a)).json()["reminders_muted"] is False
    assert client.put(f"{URL}/{club.id}/reminders", json={"muted": True}, headers=auth(out)).status_code == 404


def test_clubs_per_group_are_limited(db, world, monkeypatch):
    a, g = world[0], world[3]
    monkeypatch.setattr(clubs, "MAX_CLUBS", 1)
    with pytest.raises(Exception, match="many journal clubs"):
        clubs.create_club(db, a.id, g.id, "Two")
    assert db.query(JournalClub).count() == 1
