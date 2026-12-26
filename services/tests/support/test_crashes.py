"""Crash counts hold a route pattern, a digest and a number: nothing that says who or what page."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from agora.modules.support import crashes
from agora.modules.support.models import CrashCount
from tests.conftest import auth

NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)


def _post(client, route, digest="", **kw):
    return client.post("/v1/support/crash", json={"route": route, "digest": digest}, **kw)


def test_counts_by_route_and_digest_for_staff(client, db, make_user):
    member, staff = make_user(), make_user()
    for _ in range(2):
        assert _post(client, "/chats/[groupId]", "123456").status_code == 202
    assert _post(client, "/", headers=auth(member)).status_code == 202
    assert client.get("/v1/support/crashes", headers=auth(member)).status_code == 403
    assert client.get("/v1/support/crashes").status_code == 401
    out = client.get("/v1/support/crashes", headers=auth(staff, "moderator")).json()
    assert out["total"] == 3 and out["different"] == 2
    assert [(i["route"], i["digest"], i["count"]) for i in out["items"]] == [("/chats/[groupId]", "123456", 2), ("/", "", 1)]
    db.expire_all()
    stored = [{k: v for k, v in vars(r).items() if k[0] != "_"} for r in db.scalars(select(CrashCount))]
    assert member.id not in str(stored)
    assert set(stored[0]) == {"id", "day", "platform", "release", "route", "digest", "count", "created_at", "updated_at"}


@pytest.mark.parametrize("route", ["", "chats", "/chats/0f8fad5b-d9cb-469f-a165-70867728950e", "/chats/42", "/profile/u_ada",
                                   "/search?q=x", "/search#a", "/a b", "/Ada", "/chats/[group id]", "/x\n", "//evil.example",
                                   "/" + "/".join("a" * 9), "/a@b.example", "/chats/[42]"])
def test_anything_that_is_not_a_pattern_is_refused(client, db, route):
    assert _post(client, route).status_code == 422
    assert list(db.scalars(select(CrashCount))) == []


def test_a_digest_is_not_a_message(client):
    for d in ("could not read ada@example.org", "x" * 41, "a.b"):
        assert _post(client, "/home", d).status_code == 422


def test_limited_per_network(client):
    codes = [_post(client, "/home").status_code for _ in range(crashes.PER_MINUTE + 2)]
    assert codes == [202] * crashes.PER_MINUTE + [429, 429]


def test_the_number_of_rows_a_day_is_bounded(db, monkeypatch):
    monkeypatch.setattr(crashes, "MAX_ROWS_PER_DAY", 3)
    for i in range(6):
        crashes.record(db, "/home", f"d{i}", NOW)
    crashes.record(db, "/home", "d0", NOW)  # a known one still counts under its own name
    out = crashes.summary(db, 1, NOW)
    assert {(i["route"], i["digest"]): i["count"] for i in out["items"]} == {
        ("/home", "d0"): 2, ("/home", "d1"): 1, ("/home", "d2"): 1, (crashes.OTHER, ""): 3}


def test_window_and_retention(db):
    for d in (0, 6, 8, 40):
        crashes.record(db, "/home", "", NOW - timedelta(days=d))
    assert crashes.summary(db, 7, NOW)["total"] == 2 and crashes.summary(db, 30, NOW)["total"] == 3
    assert crashes.purge(db, NOW) == {"deleted": 1}


def test_errors_group_by_app_and_release(client, db):
    send = lambda **kw: client.post("/v1/support/crash", json={"route": "/chats/[groupId]", "digest": "abc", **kw})
    assert send(platform="ios", release="1.2.0+5").status_code == 202
    assert send(platform="ios", release="1.2.0+5").status_code == 202
    assert send().status_code == 202  # an older web app sends neither
    out = crashes.summary(db, 1)
    assert [(r["platform"], r["release"], r["count"]) for r in out["releases"]] == [("ios", "1.2.0+5", 2), ("web", "", 1)]
    assert out["total"] == 3 and out["items"][0]["platform"] == "ios"


@pytest.mark.parametrize("extra", [{"platform": "symbian"}, {"release": "1.0 <script>"}, {"release": "x" * 41}])
def test_app_and_release_are_shape_checked(client, extra):
    assert client.post("/v1/support/crash", json={"route": "/home", **extra}).status_code == 422
