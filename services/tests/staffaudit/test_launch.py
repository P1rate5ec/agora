"""The staff "Launch" page: totals from existing records, never an exact small number, never a member id."""
from __future__ import annotations

import csv
import io
import itertools
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import inspect

from agora.core.events import EventOutbox
from agora.core.sideeffects import SideEffect
from agora.modules.account.models import AccountAdmission, AccountProvisioning
from agora.modules.feed.models import FeedPost
from agora.modules.matching.models import Outcome
from agora.modules.moderation.models import Report
from agora.modules.notifications.models import EmailOutbox, NotificationItem
from agora.modules.profile.models import Profile
from agora.modules.questions.models import Question
from agora.modules.requests.models import ConnectRequest, pair_key
from agora.modules.staffaudit import launch, launch_view
from agora.modules.staffaudit.models import LaunchCount, StaffAccess
from agora.modules.support import crashes
from agora.modules.support.models import Ticket
from agora.modules.waitlist.models import WaitlistEntry, WaitlistInvite
from tests.conftest import auth

NOW = datetime(2026, 12, 23, 6, 0, tzinfo=UTC)  # a Wednesday; the last full day is the 22nd
MOD = "moderator"


def ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


@pytest.fixture
def join(db, make_user):
    n = itertools.count()

    def _join(days: float, invited: float | None = None, **kw):
        u = make_user(**kw)
        db.add(AccountAdmission(user_id=u.id, via="invite", created_at=ago(days)))
        if invited is not None:
            db.add(WaitlistInvite(entry_id=f"gone{next(n)}", delivery="sent", invited_by="s", created_at=ago(invited),
                                  used_at=ago(days), used_by=u.id))
        db.flush()
        return u

    return _join


def request(db, a, b: str, days: float, status: str = "pending", answered: float | None = None) -> None:
    db.add(ConnectRequest(from_user_id=a.id, to_user_id=b, pair_key=pair_key(a.id, b), status=status, created_at=ago(days),
                          responded_at=None if answered is None else ago(answered)))
    db.flush()


def total(db, key: str, now: datetime = NOW) -> int:
    return launch.compute(db, now)[("total", "", key)]


def test_small_number_rule_covers_every_number_and_every_difference():
    assert [launch_view.people(launch.low_of(n)) for n in (0, 1, 4, 5, 9, 20, 24)] == [
        "fewer than 5"] * 3 + ["5 to 9"] * 2 + ["20 to 24"] * 2
    # Every total and part that could stand behind what is shown: the difference is never a single number.
    for whole, part in itertools.product(range(60), range(60)):
        if part > whole:
            continue
        shown = (launch.low_of(whole), launch.low_of(part))
        possible = {w - p for w in range(shown[0], shown[0] + 5) for p in range(shown[1], shown[1] + 5) if p <= w}
        assert whole - part in possible and len(possible) >= 5


def test_funnel_from_existing_records(db, join, make_user):
    people = [join(20 - i, invited=21) for i in range(7)]
    for u in people:
        db.add(Profile(user_id=u.id, onboarding={"finished_at": ago(12).isoformat()}))
        db.add(Outcome(user_id=u.id, other_id="x", kind="skip", created_at=ago(11)))
    for i, u in enumerate(people[:6]):
        request(db, u, f"other{i}", 10, "accepted", answered=9)
        request(db, u, f"more{i}", 8)  # a second request is not a second person
    for u in people[:5]:
        db.add(FeedPost(status_id=f"p{u.id}", account_id="1", user_id=u.id, posted_at=ago(9)))
    db.add(FeedPost(status_id="dm", account_id="1", user_id=people[5].id, posted_at=ago(9), visibility="direct"))
    for i in range(6):
        db.add(WaitlistEntry(email=f"w{i}@example.org", field="biology", status="confirmed" if i < 5 else "pending", consent_version="1",
                             consent_sender="s", consented_at=ago(30), expires_at=ago(28), confirmed_at=ago(29) if i < 5 else None))
    for delivery, revoked in (("queued", None), ("refused", None), ("sent", ago(1))):  # none of these reached anybody
        db.add(WaitlistInvite(entry_id=f"e{delivery}", delivery=delivery, invited_by="s", revoked_at=revoked, created_at=ago(5)))
    for _ in range(3):
        db.add(WaitlistInvite(delivery="link", invited_by="s", created_at=ago(5)))
    # Not members: an AI agent, staff, someone who never passed the check.
    make_user(is_agent=True)
    make_user(is_admin=True)
    make_user(adult_confirmed=False)
    db.add(AccountAdmission(user_id=make_user().id, via="staff"))
    db.flush()
    raw: dict = {}
    keep, launch.low_of = launch.low_of, lambda n: n  # the exact counts, to check the arithmetic
    try:
        raw = launch.compute(db, NOW)
    finally:
        launch.low_of = keep
    got = {k: raw[("total", "", k)] for k in launch_view.STEPS}
    assert got == {"confirmed": 12, "invited": 10, "joined": 7, "onboarded": 7, "suggestion": 7, "sent": 6, "accepted": 6,
                   "posted": 5, "week1": got["week1"], "week2": got["week2"]}
    assert raw[("day", "2026-12-12", "suggestion")] == 7 and raw[("day", "2026-12-13", "sent")] == 6
    assert raw[("day", "2026-12-03", "joined")] == 1
    assert sum(n for (s, _, m), n in raw.items() if s == "day" and m == "joined") == 7
    assert total(db, "median_hours") == 8 * 24  # waits of 6 to 11 days, in whole days


def test_median_needs_five_people(db, join):
    for i in range(4):
        request(db, join(10), f"o{i}", 9, "accepted", answered=8)
    assert ("total", "", "median_hours") not in launch.compute(db, NOW)
    request(db, join(10), "o9", 9, "accepted", answered=9)
    assert total(db, "median_hours") == 48  # two days, the one-day wait does not move the middle


def test_came_back_in_week_one_and_two(db, join):
    early = [join(20) for _ in range(5)]
    new = [join(3) for _ in range(5)]  # their first week is not over: not in the base and not counted as lost
    for u in early:
        db.add(NotificationItem(user_id=u.id, kind="k", title="t", read_at=ago(19.5)))  # the first day is not "back"
    for u in new:
        db.add(NotificationItem(user_id=u.id, kind="k", title="t", read_at=ago(1)))
    db.flush()
    assert [total(db, k) for k in ("week1", "week1_base", "week2", "week2_base")] == [0, 5, 0, 5]
    for u in early:
        db.add(Question(author_id=u.id, title="q", created_at=ago(16)))
        db.add(NotificationItem(user_id=u.id, kind="k", title="t", read_at=ago(8)))
    db.flush()
    assert [total(db, k) for k in ("week1", "week1_base", "week2", "week2_base")] == [5, 5, 5, 5]


def test_cohorts_by_invite_week_and_too_early(db, join):
    for _ in range(6):
        join(20, invited=22)  # Tuesday 2026-12-01, so the week that starts on 11-30
        join(1.5, invited=2)  # Monday 2026-12-21
    launch.refresh(db, NOW)
    cohorts = {c["start"]: c["steps"] for c in launch_view.figures(db)["cohorts"]}
    assert set(cohorts) == {"2026-11-30", "2026-12-21"}
    old, new = cohorts["2026-11-30"], cohorts["2026-12-21"]
    assert old["invited"]["text"] == old["joined"]["text"] == "5 to 9" and old["week2"]["text"] == "fewer than 5"
    assert new["joined"]["text"] == "5 to 9" and new["week1"] is None and new["week2"] is None


def test_deleted_members_leave_every_figure(client, db, join):
    people = [join(5, invited=6) for _ in range(5)]
    for i, u in enumerate(people):
        request(db, u, f"o{i}", 4)
        db.add(Question(author_id=u.id, title="q", created_at=ago(4)))
    db.commit()
    launch.refresh(db, NOW)
    keys = ("invited", "joined", "sent", "posted")
    low = {(r.scope, r.metric): r.low for r in db.query(LaunchCount) if r.scope in ("total", "cohort")}
    assert all(low[(s, k)] == 5 for s in ("total", "cohort") for k in keys)
    from agora.modules.account import api as account

    account.delete_account(db, people[0].id)
    db.commit()
    launch.refresh(db, NOW + timedelta(days=1))
    assert {r.low for r in db.query(LaunchCount) if r.metric in keys} == {0}


def test_job_runs_once_a_day_and_keeps_confirmed_days(db):
    for i in range(5):
        db.add(WaitlistEntry(email=f"w{i}@example.org", field="biology", status="confirmed", consent_version="1", consent_sender="s",
                             consented_at=ago(2), expires_at=ago(1), confirmed_at=ago(1)))
    db.flush()
    assert launch.refresh(db, NOW) == {"day": "2026-12-22", "counted": True}
    assert launch.refresh(db, NOW + timedelta(hours=5))["counted"] is False
    db.query(WaitlistEntry).delete()  # they joined, so their rows are gone
    assert launch.refresh(db, NOW + timedelta(days=1))["counted"] is True
    row = db.query(LaunchCount).filter_by(scope="day", bucket="2026-12-22", metric="confirmed").one()
    assert row.low == 5
    assert db.query(LaunchCount).filter_by(scope="run").count() == 1


def test_table_holds_no_id_and_no_exact_number(db, join):
    ids = {join(5, invited=6).id for _ in range(7)}
    launch.refresh(db, NOW)
    assert {c["name"] for c in inspect(db.get_bind()).get_columns("staffaudit_launch_counts")} == {
        "id", "created_at", "updated_at", "scope", "bucket", "metric", "low"}
    rows = db.query(LaunchCount).all()
    assert not {r.bucket for r in rows} & ids and all(r.low % 5 == 0 for r in rows if r.metric != "median_hours")


def test_routes_are_for_staff_and_the_export_is_logged(client, db, join, make_user):
    for _ in range(6):
        join(5, invited=6)
    staff, member = make_user("Staff"), make_user("Member")
    db.commit()
    empty = client.get("/v1/staffaudit/launch", headers=auth(staff, MOD)).json()
    assert empty["last_day"] is None and empty["steps"] == [] and empty["days"] == []
    launch.refresh(db, NOW)
    db.commit()
    for method, path in (("GET", "/launch"), ("GET", "/launch/health"), ("POST", "/launch/export")):
        assert client.request(method, f"/v1/staffaudit{path}", headers=auth(member)).status_code == 403
    page = client.get("/v1/staffaudit/launch", headers=auth(staff, MOD)).json()
    assert page["last_day"] == "2026-12-22" and len(page["days"]) == launch.DAYS and page["days"][0]["start"] == "2026-12-22"
    assert {s["key"]: s["people"]["text"] for s in page["steps"]}["joined"] == "5 to 9"
    r = client.post("/v1/staffaudit/launch/export", headers=auth(staff, MOD))
    assert r.headers["content-type"].startswith("text/csv") and "agora-launch-2026-12-22.csv" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text)))
    assert ["total", "", "Joined", "5 to 9", ""] in rows and ["day", "2026-12-22", "Joined", "fewer than 5", ""] in rows
    db.expire_all()
    assert [a.staff_user_id for a in db.query(StaffAccess).filter_by(action="staffaudit.launch_export")] == [staff.id]


def test_health_reuses_the_staff_sources(client, db, make_user):
    staff = make_user("Staff")
    db.add_all([AccountProvisioning(user_id="a", zulip_status="failed", created_at=ago(2)),
                AccountProvisioning(user_id="b", zulip_status="pending"),
                EmailOutbox(user_id="a", kind="notice", subject="s", text="t", status="failed"),
                WaitlistInvite(entry_id="e", delivery="refused", invited_by="s", created_at=ago(3)),
                SideEffect(kind="notify.push", status="dead", created_at=ago(4)),
                EventOutbox(event_id="e", type="x", status="dead", created_at=ago(6)),
                Report(target_kind="user", target_id="t", reason="spam", created_at=ago(1)),
                Report(target_kind="user", target_id="t", reason="spam", status="resolved", created_at=ago(9)),
                Ticket(user_id="a", category="bug", subject="s", last_activity_at=ago(2)),
                Ticket(user_id="a", category="feedback", subject="s", last_activity_at=ago(1)),
                Ticket(user_id="a", category="privacy", subject="s", status="closed", last_activity_at=ago(5))])
    crashes.record(db, "/home", "")
    db.commit()
    out = client.get("/v1/staffaudit/launch/health", headers=auth(staff, MOD)).json()
    got = {i["key"]: (i["count"], i["oldest_at"]) for i in out["items"]}
    assert {k: v[0] for k, v in got.items()} == {
        "setup_failed": 1, "mail_waiting": 0, "mail_failed": 1, "invites_undelivered": 1, "replies_failed": 0, "deliveries_dead": 2,
        "page_errors": 1, "reports": 1, "appeals": 0, "tickets": 1, "privacy": 0, "feedback": 1}
    assert got["reports"][1] == ago(1).isoformat() and got["deliveries_dead"][1][:16] == ago(6).isoformat()[:16]


def test_works_while_a_counted_module_is_off(db, join, monkeypatch):
    from agora.core.release_gate import FeatureUnavailable
    from agora.modules.feed import api as feed

    def off(_db):
        raise FeatureUnavailable("feed")

    monkeypatch.setattr(feed, "posting_times", off)
    for _ in range(5):
        join(3)
    assert total(db, "joined") == 5 and total(db, "posted") == 0
