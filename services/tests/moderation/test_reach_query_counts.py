"""Lists that apply the one contact rule do it in batches: the number of SQL statements a list request runs must not
grow with the number of rows (5 rows vs 50 rows from 50 different people). A per-row lookup (is_reachable, a block
check, a profile read per row) shows up here as a count that grows with the rows."""
from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from datetime import timedelta

import pytest
from sqlalchemy import event

from agora.core import db as core_db
from agora.core import groups as core
from agora.core.ids import utcnow
from tests.conftest import auth

SMALL, LARGE = 5, 50
# Allowed growth from 5 to 50 rows: a few statements (e.g. a second page of a batch IN (...)), never one per row.
SLACK = 6


@contextmanager
def counting():
    seen: list[str] = []

    def on(_conn, _cursor, statement, _params, _context, _many):
        seen.append(statement)

    engine = core_db.get_engine()
    event.listen(engine, "before_cursor_execute", on)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", on)


@pytest.fixture(autouse=True)
def _no_rate_limits(monkeypatch):
    from agora.core import http

    async def always(*_a, **_k):
        return True

    monkeypatch.setattr(http, "allow_async", always)


def _people(make_user, n: int, prefix: str = "Kelp researcher") -> list:
    return [make_user(f"{prefix} {i:02d}", age_checked=True) for i in range(n)]


# ---- one setup per list: (viewer, request) for n rows ------------------------------------------------------------
def notifications(db, make_user, client, n):
    from agora.core.notify import notify

    viewer = make_user("Viewer")
    for u in _people(make_user, n):
        notify(db, viewer.id, "connect_request", "New connect request", f"{u.display_name} would like to connect.",
               {"request_id": f"r-{u.id}", "from_user_id": u.id})
    db.commit()
    return viewer, lambda: client.get("/v1/notifications", params={"limit": 100}, headers=auth(viewer))


def group_members(db, make_user, client, n):
    viewer = make_user("Viewer")
    g = core.create_group(db, "Big lab", viewer.id, [u.id for u in _people(make_user, n)])
    db.commit()
    return viewer, lambda: client.get(f"/v1/groups/{g.id}/members", headers=auth(viewer))


def requests_inbox(db, make_user, client, n):
    from agora.modules.requests.models import ConnectRequest, pair_key

    viewer = make_user("Viewer")
    for u in _people(make_user, n):
        db.add(ConnectRequest(from_user_id=u.id, to_user_id=viewer.id, note="hello", pair_key=pair_key(u.id, viewer.id)))
    db.commit()
    return viewer, lambda: client.get("/v1/requests/incoming", headers=auth(viewer))


def questions_list(db, make_user, client, n):
    from agora.modules.questions.models import Question

    viewer = make_user("Viewer")
    for i, u in enumerate(_people(make_user, n)):
        db.add(Question(author_id=u.id, title=f"How do you keep kelp cultures alive, take {i}?", body="Details.",
                        created_at=utcnow() - timedelta(minutes=i)))
    db.commit()
    return viewer, lambda: client.get("/v1/questions", params={"limit": 50, "sort": "new"}, headers=auth(viewer))


def feed_home(db, make_user, client, n, social=None):
    from agora.core.bridge import get_social_bridge

    social = get_social_bridge()
    viewer = make_user("Viewer")
    for u in _people(make_user, n):
        social.follow(viewer.mastodon_account_id, u.mastodon_account_id)
        social.post_status(u.mastodon_account_id, f"kelp note from {u.display_name}")
    return viewer, lambda: client.get("/v1/feed/home", params={"limit": 50}, headers=auth(viewer))


def _profiles(db, people):
    from agora.modules.matching import api as matching
    from agora.modules.profile.models import Profile

    for u in people:
        db.add(Profile(user_id=u.id, display_name=u.display_name, bio="kelp bleaching in cold-water tanks",
                       fields=["marine biology"], topics=["kelp aquaculture"]))
    db.commit()
    for u in people:
        matching.refresh_fingerprint(db, u.id)
    db.commit()


def people_search(db, make_user, client, n):
    viewer = make_user("Viewer")
    _profiles(db, [viewer, *_people(make_user, n)])
    return viewer, lambda: client.get("/v1/search", params={"q": "Kelp researcher", "type": "people"},
                                      headers=auth(viewer))


def suggestions(db, make_user, client, n):
    viewer = make_user("Viewer")
    _profiles(db, [viewer, *_people(make_user, n)])
    return viewer, lambda: client.get("/v1/matching/suggestions", params={"limit": 50}, headers=auth(viewer))


LISTS: dict[str, Callable] = {
    "notifications": notifications,
    "group_members": group_members,
    "requests_inbox": requests_inbox,
    "questions_list": questions_list,
    "feed_home": feed_home,
    "people_search": people_search,
    "suggestions": suggestions,
}


def _count(db, make_user, client, setup, n) -> tuple[int, int]:
    _viewer, call = setup(db, make_user, client, n)
    call()  # warm caches that are per process, not per row
    with counting() as seen:
        r = call()
    assert r.status_code == 200, r.text
    body = r.json()
    items = body if isinstance(body, list) else (body.get("items") or body.get("results") or [])
    return len(seen), len(items)


@pytest.mark.parametrize("name", sorted(LISTS))
def test_list_queries_do_not_grow_with_rows(client, db, make_user, name):
    small, n_small = _count(db, make_user, client, LISTS[name], SMALL)
    core_db.Base.metadata.drop_all(core_db.get_engine())  # a fresh world for the large run
    core_db.Base.metadata.create_all(core_db.get_engine())
    db.expunge_all()
    large, n_large = _count(db, make_user, client, LISTS[name], LARGE)
    assert n_large > n_small, f"{name}: the large run listed {n_large} rows, the small {n_small}"
    assert large - small <= SLACK, f"{name}: {small} statements for {n_small} rows, {large} for {n_large}"
