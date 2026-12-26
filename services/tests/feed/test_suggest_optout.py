"""The member's "suggest my public posts to people who don't follow me" setting, on every path that suggests posts.
Followers keep seeing the posts; a younger member's posts are never suggested to non-followers either."""
import pytest

from agora.modules.feed import classic, service
from agora.modules.feed.foryou import pipeline, prefs


@pytest.fixture
def people(db, social, make_user):
    me, shy, fan = make_user("Me"), make_user("Shy"), make_user("Fan")
    social.follow(fan.mastodon_account_id, shy.mastodon_account_id)
    return me, shy, fan


def _post(db, social, author, text, visibility="public") -> str:
    sid = social.post_status(author.mastodon_account_id, text, visibility)
    service.index_status(db, {"status_id": sid, "account_id": author.mastodon_account_id, "text": text,
                              "visibility": visibility})
    db.commit()
    return sid


def _opt_out(db, user) -> None:
    prefs.update(db, user, {"recommendable": False})
    db.commit()


def _ids(items) -> list[str]:
    return [i["id"] for i in items]


def test_default_for_you_honours_opt_out(db, social, people):
    me, shy, fan = people
    sid = _post(db, social, shy, "only for people who follow me")
    assert _ids(classic.rank_for_you(db, me)) == [sid]
    _opt_out(db, shy)
    assert _ids(classic.rank_for_you(db, me)) == []
    assert _ids(classic.rank_for_you(db, fan)) == [sid]
    assert _ids(classic.rank_for_you(db, shy)) == [sid]  # own post


def test_repost_by_a_followed_member_is_not_a_way_around_it(db, social, people):
    me, shy, fan = people
    sid = _post(db, social, shy, "not for strangers")
    _opt_out(db, shy)
    social.follow(me.mastodon_account_id, fan.mastodon_account_id)
    row = {**social.get_status(sid), "boosted_by_account_id": fan.mastodon_account_id, "timeline_id": "r1"}
    social.home_timeline = lambda account_id, limit=40, max_id=None: [] if max_id else [row]
    social.public_timeline = lambda limit=40, max_id=None, as_account=None: []
    assert _ids(classic.rank_for_you(db, me)) == []


def test_default_for_you_never_suggests_a_younger_members_post(db, social, people, monkeypatch):
    me, shy, fan = people
    sid = _post(db, social, shy, "hello")
    monkeypatch.setattr(prefs, "is_minor", lambda db, uid: uid == shy.id)
    monkeypatch.setattr(service, "_teen_ok", lambda db, a, b: True)
    assert _ids(classic.rank_for_you(db, me)) == []
    assert _ids(classic.rank_for_you(db, fan)) == [sid]


def test_later_for_you_pages_honour_an_opt_out_made_meanwhile(client, db, social, people, make_user):
    from tests.conftest import auth

    me, shy, _fan = people
    other = make_user("Other")
    for i in range(3):
        _post(db, social, shy, f"shy {i}")
        _post(db, social, other, f"other {i}")
    first = client.get("/v1/feed/for-you?limit=2", headers=auth(me)).json()
    _opt_out(db, shy)
    seen, cursor = [], first["next_max_id"]
    while cursor:
        page = client.get(f"/v1/feed/for-you?limit=2&max_id={cursor}", headers=auth(me)).json()
        seen += page["items"]
        cursor = page["next_max_id"]
    assert seen and all(i["account_id"] == other.mastodon_account_id for i in seen)


def test_suggested_discussions_leave_out_opted_out_authors(db, social, people, make_user):
    me, shy, fan = people
    sid = _post(db, social, shy, "a finding I only want followers to be shown")
    group = service.discuss(db, fan, sid)["group_id"]
    other = make_user("Other")
    assert [g["group_id"] for g in service.suggestions(db, other)["groups"]] == [group]
    _opt_out(db, shy)
    assert service.suggestions(db, other)["groups"] == []
    social.follow(me.mastodon_account_id, shy.mastodon_account_id)
    assert [g["group_id"] for g in service.suggestions(db, me)["groups"]] == [group]


def test_default_for_you_never_embeds_followers_only_text(db, social, people, monkeypatch):
    me, shy, _ = people
    social.follow(me.mastodon_account_id, shy.mastodon_account_id)
    social.post_status(shy.mastodon_account_id, "secret followers text", "private")
    social.post_status(shy.mastodon_account_id, "open text", "public")
    monkeypatch.setattr("agora.modules.matching.api.fingerprint_vector", lambda db, uid: [1.0] * 256)
    seen: list[str] = []
    monkeypatch.setattr(pipeline, "_embed_cached", lambda t: seen.append(t) or [1.0] * 256)
    assert len(classic.rank_for_you(db, me)) == 2
    assert seen == ["open text"]


def test_default_for_you_respects_personalisation_off(db, social, people, monkeypatch):
    me, shy, _ = people
    social.post_status(shy.mastodon_account_id, "open text", "public")
    prefs.update(db, me, {"personalize": False})
    db.commit()
    monkeypatch.setattr("agora.modules.matching.api.fingerprint_vector",
                        lambda db, uid: pytest.fail("profile used"))
    assert len(classic.rank_for_you(db, me)) == 1


def test_default_for_you_reads_past_the_engines_40_per_call(db, social, people):
    me, shy, _ = people
    for i in range(70):
        social.post_status(shy.mastodon_account_id, f"post {i}", "public")

    def public(limit=40, max_id=None, as_account=None):
        rows = [s for s in reversed(social.statuses)]
        start = 0 if max_id is None else next(n for n, s in enumerate(rows) if s["id"] == max_id) + 1
        return rows[start:start + min(limit, 40)]

    social.public_timeline = public
    assert len(classic.rank_for_you(db, me, limit=100)) == 70
