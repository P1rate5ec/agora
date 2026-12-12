"""Cursor paging for /feed/home and /feed/for-you, the per-member posts list and the "do I follow" reads."""
from datetime import timedelta

import pytest

from agora.core.ids import utcnow
from agora.modules.feed import paging
from agora.modules.feed.models import FeedForYouSnapshot
from agora.modules.moderation import safety
from agora.modules.moderation import service as moderation
from tests.conftest import auth


def post(social, author, text, visibility="public", minutes=10) -> str:
    sid = social.post_status(author.mastodon_account_id, text, visibility)
    social.get_status(sid)["created_at"] = (utcnow() - timedelta(minutes=minutes)).isoformat()
    return sid


@pytest.fixture
def paged_home(social, monkeypatch):
    """The stand-in engine ignores max_id; page it like the real engine (newest first, strictly older than max_id)."""
    def home_timeline(account_id, limit=40, max_id=None):
        mine = social.follows.get(account_id, set()) | {account_id}
        rows = [s for s in reversed(social.statuses) if s["account_id"] in mine]
        if max_id:
            ids = [s["id"] for s in rows]
            rows = rows[ids.index(max_id) + 1:] if max_id in ids else []
        return rows[:limit]
    monkeypatch.setattr(social, "home_timeline", home_timeline)


def walk(client, user, url, limit):
    seen, cursor, pages = [], None, 0
    while True:
        r = client.get(url, params={"limit": limit, **({"max_id": cursor} if cursor else {})}, headers=auth(user))
        assert r.status_code == 200, r.text
        body = r.json()
        seen += [i["id"] for i in body["items"]]
        cursor, pages = body["next_max_id"], pages + 1
        if cursor is None or pages > 50:
            return seen, pages


def test_home_pages_through_the_engine_cursor(client, social, make_user, paged_home):
    me, friend = make_user("Me"), make_user("Friend")
    social.follow(me.mastodon_account_id, friend.mastodon_account_id)
    sids = [post(social, friend, f"post {n}") for n in range(7)]
    seen, pages = walk(client, me, "/v1/feed/home", 3)
    assert seen == list(reversed(sids)) and pages == 4  # 3 + 3 + 1, then the empty end page


def test_home_cursor_counts_posts_hidden_for_the_viewer(client, db, social, make_user, paged_home):
    me, friend, muted = make_user("Me"), make_user("Friend"), make_user("Muted")
    for u in (friend, muted):
        social.follow(me.mastodon_account_id, u.mastodon_account_id)
    a = post(social, friend, "a")
    post(social, muted, "b")
    safety.mute(db, me.id, muted.id)
    db.commit()
    r = client.get("/v1/feed/home", params={"limit": 1}, headers=auth(me)).json()
    assert r["items"] == [] and r["next_max_id"]  # the hidden post still moves the cursor
    r = client.get("/v1/feed/home", params={"limit": 1, "max_id": r["next_max_id"]}, headers=auth(me)).json()
    assert [i["id"] for i in r["items"]] == [a]


def test_for_you_pages_are_stable_without_duplicates(client, db, social, make_user):
    me, others = make_user("Me"), [make_user(f"Author {n}") for n in range(5)]
    for n in range(12):
        post(social, others[n % 5], f"note number {n}", minutes=n + 1)
    first = client.get("/v1/feed/for-you", params={"limit": 5}, headers=auth(me)).json()
    order = [i["id"] for i in first["items"]]
    snap = db.query(FeedForYouSnapshot).filter_by(user_id=me.id).one()
    ranked = [e["id"] for e in snap.items]
    post(social, others[0], "brand new post arriving mid-session", minutes=0)  # must not shift the pages
    cursor = first["next_max_id"]
    while cursor:
        page = client.get("/v1/feed/for-you", params={"limit": 5, "max_id": cursor}, headers=auth(me)).json()
        assert page["ranker"] == "classic" and all("score" in i for i in page["items"])
        order += [i["id"] for i in page["items"]]
        cursor = page["next_max_id"]
    assert order == ranked and len(order) == len(set(order)) == 12
    db.expire_all()
    assert db.query(FeedForYouSnapshot).count() == 0  # gone after the last page


def test_for_you_cursor_is_private_and_expires(client, db, social, make_user):
    me, other, author = make_user("Me"), make_user("Other"), make_user("Author")
    for n in range(4):
        post(social, author, f"post {n}")
    cursor = client.get("/v1/feed/for-you", params={"limit": 2}, headers=auth(me)).json()["next_max_id"]
    assert client.get("/v1/feed/for-you", params={"max_id": cursor}, headers=auth(other)).status_code == 410
    assert client.get("/v1/feed/for-you", params={"max_id": "garbage"}, headers=auth(me)).status_code == 410
    snap = db.query(FeedForYouSnapshot).filter_by(user_id=me.id).one()
    snap.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    r = client.get("/v1/feed/for-you", params={"max_id": cursor}, headers=auth(me))
    assert r.status_code == 410 and r.json()["detail"]["code"] == "cursor_expired"


def test_for_you_later_pages_drop_authors_blocked_meanwhile(client, db, social, make_user):
    me, author = make_user("Me"), make_user("Author")
    for n in range(4):
        post(social, author, f"post {n}")
    first = client.get("/v1/feed/for-you", params={"limit": 2}, headers=auth(me)).json()
    moderation.block(db, me.id, author.id)
    db.commit()
    page = client.get("/v1/feed/for-you", params={"max_id": first["next_max_id"]}, headers=auth(me)).json()
    assert page["items"] == [] and page["next_max_id"] is None


def test_short_for_you_keeps_no_snapshot(client, db, social, make_user):
    me, author = make_user("Me"), make_user("Author")
    post(social, author, "only one")
    r = client.get("/v1/feed/for-you", headers=auth(me)).json()
    assert len(r["items"]) == 1 and r["next_max_id"] is None
    assert db.query(FeedForYouSnapshot).count() == 0
    assert paging.clamp(500) == 40


# ---- a member's posts
def index(client, author, text, visibility="public"):
    r = client.post("/v1/feed/posts", json={"text": text, "visibility": visibility}, headers=auth(author))
    assert r.status_code == 201, r.text
    return r.json()["status_id"]


def test_user_posts_respect_audience_and_page(client, social, make_user):
    me, author = make_user("Me"), make_user("Author")
    pub = [index(client, author, f"public {n}") for n in range(3)]
    index(client, author, "followers only", "private")
    index(client, author, "direct", "direct")
    seen, _ = walk(client, me, f"/v1/feed/users/{author.id}/posts", 2)
    assert set(seen) == set(pub)  # the engine (as the viewer) drops followers-only and direct posts
    social.follow(me.mastodon_account_id, author.mastodon_account_id)
    seen, _ = walk(client, me, f"/v1/feed/users/{author.id}/posts", 2)
    assert len(seen) == 4 and len(set(seen)) == 4
    mine, _ = walk(client, author, f"/v1/feed/users/{author.id}/posts", 10)
    assert len(mine) == 5


def test_user_posts_blocked_muted_and_teen(client, db, social, make_user):
    me, author, other = make_user("Me"), make_user("Author"), make_user("Other")
    index(client, author, "hello")
    safety.mute(db, me.id, author.id)
    db.commit()
    r = client.get(f"/v1/feed/users/{author.id}/posts", headers=auth(me)).json()
    assert r["items"] == [] and r["muted"] is True
    moderation.block(db, author.id, other.id)
    db.commit()
    assert client.get(f"/v1/feed/users/{author.id}/posts", headers=auth(other)).status_code == 404
    assert client.get("/v1/feed/users/nobody/posts", headers=auth(me)).status_code == 404


def test_user_posts_hidden_by_the_teen_rule(client, db, make_user, monkeypatch):
    me, teen = make_user("Adult"), make_user("Teen")
    index(client, teen, "hi")
    monkeypatch.setattr("agora.modules.moderation.api.may_reach", lambda db, a, b: False)
    assert client.get(f"/v1/feed/users/{teen.id}/posts", headers=auth(me)).status_code == 404


# ---- do I follow
def test_follow_reads_batch_in_one_engine_call(client, db, social, make_user, monkeypatch):
    me, a, b, c = make_user("Me"), make_user("A"), make_user("B"), make_user("C")
    social.follow(me.mastodon_account_id, a.mastodon_account_id)
    social.follow(me.mastodon_account_id, c.mastodon_account_id)
    moderation.block(db, c.id, me.id)
    db.commit()
    calls = []
    real = social.following
    monkeypatch.setattr(social, "following", lambda acct: calls.append(acct) or real(acct))
    r = client.get("/v1/feed/following", params={"user_ids": f"{a.id},{b.id},{c.id},nobody"}, headers=auth(me))
    assert r.json() == {"following": {a.id: True, b.id: False, c.id: False, "nobody": False}}
    assert calls == [me.mastodon_account_id]
    assert client.get(f"/v1/feed/follow/{a.id}", headers=auth(me)).json() == {"user_id": a.id, "following": True}
    assert client.get(f"/v1/feed/follow/{b.id}", headers=auth(me)).json()["following"] is False
