"""Saved posts (/feed/bookmarks): cursor paging with the engine's own cursor, like Home (`next_max_id` -> `max_id`)."""
import pytest

from agora.modules.bridge.mastodon_client import PagedList
from tests.conftest import auth


@pytest.fixture
def paged_bookmarks(social, monkeypatch):
    """Page the stand-in engine like the real one: newest first, strictly after the cursor, cursor beside the page."""
    calls = []

    def bookmarks(account_id, limit=40, max_id=None):
        calls.append(limit)
        rows = list(reversed(social.bookmarked.get(account_id, [])))
        if max_id:
            rows = rows[rows.index(max_id) + 1:] if max_id in rows else []
        page = PagedList(social.statuses_as(account_id, rows[:limit]))
        page.next_max_id = rows[limit - 1] if len(rows) > limit else None
        return page
    monkeypatch.setattr(social, "bookmarks", bookmarks)
    return calls


def _saved(client, social, me, author, n):
    ids = [social.post_status(author.mastodon_account_id, f"finding {i}", "public") for i in range(n)]
    for sid in ids:
        assert client.post(f"/v1/feed/posts/{sid}/bookmark", headers=auth(me)).status_code == 200
    return list(reversed(ids))


def test_bookmarks_page_with_cursor_default_20(client, social, make_user, paged_bookmarks):
    me, ann = make_user("Me"), make_user("Ann")
    ids = _saved(client, social, me, ann, 45)
    first = client.get("/v1/feed/bookmarks", headers=auth(me)).json()
    assert [i["id"] for i in first["items"]] == ids[:20] and first["next_max_id"] and first["feed_linked"] is True
    got, cursor = [i["id"] for i in first["items"]], first["next_max_id"]
    while cursor:
        page = client.get("/v1/feed/bookmarks", params={"max_id": cursor}, headers=auth(me)).json()
        got += [i["id"] for i in page["items"]]
        cursor = page["next_max_id"]
    assert got == ids


def test_bookmarks_limit_is_clamped_to_50_and_split_over_engine_pages(client, social, make_user, paged_bookmarks):
    me, ann = make_user("Me"), make_user("Ann")
    ids = _saved(client, social, me, ann, 60)
    big = client.get("/v1/feed/bookmarks", params={"limit": 500}, headers=auth(me)).json()
    assert [i["id"] for i in big["items"]] == ids[:50] and big["next_max_id"]
    assert paged_bookmarks == [40, 10]  # the engine never sees more than 40 per call
    one = client.get("/v1/feed/bookmarks", params={"limit": 0}, headers=auth(me)).json()
    assert len(one["items"]) == 1


def test_bookmarks_last_page_has_no_cursor_and_stay_private(client, social, make_user, paged_bookmarks):
    me, ann = make_user("Me"), make_user("Ann")
    _saved(client, social, me, ann, 3)
    r = client.get("/v1/feed/bookmarks", headers=auth(me)).json()
    assert len(r["items"]) == 3 and r["next_max_id"] is None
    assert client.get("/v1/feed/bookmarks", headers=auth(ann)).json()["items"] == []
