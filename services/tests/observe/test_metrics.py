"""Request figures, the staff Health screen and the first week of a switched-on feature."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core import metrics
from agora.core.ids import utcnow
from agora.modules.moderation.models import Report
from agora.modules.staffaudit import health
from tests.conftest import auth


@pytest.fixture(autouse=True)
def _clean():
    metrics.reset()
    yield
    metrics.reset()


def _admin(make_user):
    return auth(make_user("Staff Sam"), "admin")


def test_counts_templates_never_addresses(client, db, make_user):
    u = make_user("Ada")
    client.get("/v1/questions/abc123", headers=auth(u))
    client.get("/v1/no/such/route/secret-token")
    metrics.flush(db)
    rows = list(db.scalars(select(metrics.RequestStat)))
    routes = {r.route for r in rows}
    assert "/v1/questions/{question_id}" in routes
    assert not any("abc123" in r or "secret" in r for r in routes)


def test_the_whole_template_is_rebuilt_and_ids_never_survive():
    full = metrics.full_template
    assert full("/v1/questions/communities", "/communities", {}) == "/v1/questions/communities"
    assert full("/v1/questions/abc123", "/questions/{question_id}", {"question_id": "abc123"}) \
        == "/v1/questions/{question_id}"
    assert full("/v1/g/9F-x/notes", "/notes", {"gid": "9F-x"}) == "/v1/g/{gid}/notes"
    assert full("/v1/g/9F.X/notes", "/notes", {}) == "/v1/g/{x}/notes"
    assert full("/v1/vault/files/a/secret/b", "/files/{name:path}", {"name": "a/secret/b"}) == "/v1/vault/files/{name:path}"
    assert full("/healthz", "/healthz", {}) == "/healthz"


def test_percentile_and_buckets():
    assert metrics.percentile([0] * 8, 0.95) is None
    assert metrics.percentile([19, 0, 0, 0, 0, 0, 0, 1], 0.5) == 50
    assert metrics.percentile([0, 0, 0, 0, 0, 0, 0, 3], 0.95) == 5001
    assert metrics.bucket_of(50) == 0 and metrics.bucket_of(51) == 1


def test_hourly_rows_add_up(db):
    for status in (200, 500):
        metrics.record("GET", "/v1/feed/home", status, 20)
        metrics.flush(db)
    [row] = list(db.scalars(select(metrics.RequestStat)))
    assert (row.count, row.errors, row.module, row.buckets[0]) == (2, 1, "feed", 2)


def test_health_screen_is_for_staff_only(client, make_user):
    assert client.get("/v1/staffaudit/health").status_code == 401
    assert client.get("/v1/staffaudit/health", headers=auth(make_user("Ada"))).status_code == 403
    body = client.get("/v1/staffaudit/health", headers=_admin(make_user)).json()
    assert body["overall"] == "down"  # no worker has ever run here
    assert {i["key"] for i in body["status"]} >= {"database", "worker", "jobs", "dead", "queue", "errors"}


def test_slowest_routes_need_enough_requests(client, db, make_user):
    for _ in range(health.MIN_REQUESTS):
        metrics.record("GET", "/v1/feed/home", 200, 900)
    metrics.record("GET", "/v1/search/all", 500, 9000)
    body = client.get("/v1/staffaudit/health", headers=_admin(make_user)).json()
    assert [r["route"] for r in body["slowest"] if r["route"].startswith(("/v1/feed", "/v1/search"))] == ["/v1/feed/home"]
    assert body["day"]["errors"] >= 1


def test_first_week_is_ranges_and_hashes_are_deleted(client, db, make_user):
    now = utcnow()
    metrics.sync_switches(db, now)
    db.commit()
    users = [make_user(f"Member {i}") for i in range(7)]
    for u in users:
        assert client.get("/v1/questions/communities", headers=auth(u)).status_code < 500
    for u in users[:3]:
        metrics.record("POST", "/v1/questions/questions", 200, 30, u.id)
    db.add(Report(reporter_id=users[0].id, source="user", target_kind="other", target_id="questions:1", reason="spam"))
    db.commit()
    metrics.flush(db)
    db.commit()
    hashes = list(db.scalars(select(metrics.FeatureUser.member_hash)))
    assert len(hashes) == 7 and not {u.id for u in users} & set(hashes)

    def week():
        return next(f for f in health.view(db)["features"] if f["module"] == "questions")

    n = week()["numbers"]
    assert n["used"] == {"low": 5, "text": "5 to 9"}
    assert n["acted"]["text"] == "fewer than 5" and n["reports"]["text"] == "fewer than 5"
    assert health.close_weeks(db, now + timedelta(days=8))["closed"] > 0
    assert list(db.scalars(select(metrics.FeatureUser))) == []
    assert week()["week_over"] and week()["numbers"]["used"]["low"] == 5


def test_a_wider_channel_starts_a_new_week(db, monkeypatch):
    from agora.core import release

    metrics.sync_switches(db)
    first = metrics.latest_switches(db)["feed"]
    state = release.state()
    changed = {**state.modules, "feed": state.modules["feed"].__class__(**{**state.modules["feed"].__dict__, "channel": "beta"})}
    monkeypatch.setattr(release, "state", lambda: type("S", (), {"modules": changed})())
    metrics.sync_switches(db, utcnow() + timedelta(days=30))
    assert metrics.latest_switches(db)["feed"].id != first.id


def test_opt_outs_and_reports_count_only_this_module(db, make_user):
    from agora.modules.moderation import api as moderation
    from agora.modules.notifications import api as notifications
    from agora.modules.notifications.models import NotificationPreference

    since = utcnow() - timedelta(hours=1)
    db.add(NotificationPreference(user_id="a", kinds={"questions.answer": {"push": False}}))
    db.add(NotificationPreference(user_id="b", kinds={"feed": {"in_app": False}}))
    db.add(Report(reporter_id="a", source="user", target_kind="chat_message", target_id="1", reason="spam"))
    db.add(Report(reporter_id=None, source="auto", target_kind="chat_message", target_id="2", reason="spam"))
    db.flush()
    assert notifications.opted_out_of(db, "questions", since) == 1
    assert moderation.reports_about(db, "chat", since, utcnow()) == 1
