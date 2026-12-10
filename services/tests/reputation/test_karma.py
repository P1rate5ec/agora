"""Reddit-style Radiants from votes: forum questions/answers and Home likes (karma.py)."""
from __future__ import annotations

from datetime import timedelta

from agora.core import events
from agora.core.ids import utcnow
from agora.modules.reputation import api, karma, service
from tests.conftest import auth


def _old(db, *users):
    """Voters must be older than a day (new-account votes are stored but not counted)."""
    for u in users:
        u.created_at = utcnow() - timedelta(days=30)
    db.flush()
    return users


def _vote(db, voter, author, item="q1", value=1, kind="question", **extra):
    events.publish(db, "questions.vote_changed", {
        "target_kind": kind, "target_id": item, "question_id": "q1", "author_id": author.id if author else None,
        "voter_id": voter.id, "value": value, "previous": 0, "anonymous": author is None, "group_id": None,
        "community": None, **extra})


def test_curve_is_one_for_one_then_diminishing():
    assert [karma.item_radiants(n) for n in (0, 1, 7, 50)] == [0, 1, 7, 50]
    assert karma.item_radiants(100) == 75 and karma.item_radiants(1000) < 200
    assert karma.item_radiants(-3) == -3 and karma.item_radiants(-500) == -15


def test_question_votes_are_post_radiants_answers_are_comment_radiants(db, make_user):
    author = make_user()
    voters = _old(db, *[make_user() for _ in range(4)])
    for v in voters[:3]:
        _vote(db, v, author, "q1")
    _vote(db, voters[3], author, "q1", -1)
    _vote(db, voters[0], author, "a1", 1, kind="post")
    b = api.breakdown(db, author.id)
    assert (b["post"], b["comment"], b["total"]) == (2, 1, 3)
    assert api.radiants(db, author.id) == 3


def test_changing_and_clearing_a_vote_moves_radiants_both_ways(db, make_user):
    author, v = make_user(), _old(db, make_user())[0]
    _vote(db, v, author, value=1)
    assert api.radiants(db, author.id) == 1
    _vote(db, v, author, value=-1)
    assert api.radiants(db, author.id) == -1
    _vote(db, v, author, value=0)
    assert api.radiants(db, author.id) == 0
    _vote(db, v, author, value=1)
    _vote(db, v, author, value=1)  # a re-delivered event counts once
    assert api.radiants(db, author.id) == 1


def test_badge_never_drops_but_radiants_do(db, make_user):
    author = make_user()
    voters = _old(db, *[make_user() for _ in range(16)])
    for v in voters[:15]:
        _vote(db, v, author, f"q{v.id}")
    assert api.rank(db, author.id)["name"] == "Scholar · Delta-V"
    for v in voters[:15]:
        _vote(db, v, author, f"q{v.id}", 0)
    r = api.rank(db, author.id)
    assert r["radiants"] == 0 and r["name"] == "Scholar · Delta-V"


def test_self_new_agent_blocked_and_anonymous_votes_earn_nothing(db, make_user, monkeypatch):
    author = make_user()
    newbie = make_user()  # created just now
    agent, blocked = _old(db, make_user(is_agent=True, owner_user_id=None), make_user())
    _old(db, author)
    from agora.modules.moderation import api as mod

    monkeypatch.setattr(mod, "is_blocked", lambda d, a, b: blocked.id in (a, b))
    for v in (author, newbie, agent, blocked):
        _vote(db, v, author)
    assert api.radiants(db, author.id) == 0
    _vote(db, _old(db, make_user())[0], None, "anon-q")  # anonymous: the event carries no author
    assert api.radiants(db, author.id) == 0


def test_pair_cap_stops_vote_rings(db, make_user):
    author, fan = make_user(), _old(db, make_user())[0]
    for i in range(14):
        _vote(db, fan, author, f"q{i}")
    assert api.radiants(db, author.id) == karma.cfg()["pair_votes_per_window"]
    # flipping an uncounted vote never makes it count
    _vote(db, fan, author, "q13", -1)
    _vote(db, fan, author, "q13", 1)
    assert api.radiants(db, author.id) == karma.cfg()["pair_votes_per_window"]


def test_moderator_removal_stops_counting_and_restore_brings_back(db, make_user):
    author = make_user()
    for v in _old(db, *[make_user() for _ in range(20)]):
        _vote(db, v, author, "q1")
    assert api.radiants(db, author.id) == 20 and api.rank(db, author.id)["level"] == "Delta-V"
    events.publish(db, "questions.status_changed", {"target_kind": "question", "target_id": "q1", "status": "removed",
                                                    "removed_by": "staff"})
    assert api.radiants(db, author.id) == 0
    assert api.rank(db, author.id)["level"] == "Rama"  # a moderator undo may lower the badge
    events.publish(db, "questions.status_changed", {"target_kind": "question", "target_id": "q1", "status": "visible",
                                                    "removed_by": "staff"})
    assert api.radiants(db, author.id) == 20


def test_home_likes_are_upvotes(db, make_user):
    author, fan = make_user(), _old(db, make_user())[0]
    events.publish(db, "feed.like_changed", {"status_id": "s1", "author_id": author.id, "voter_id": fan.id, "on": True,
                                             "is_reply": False})
    events.publish(db, "feed.like_changed", {"status_id": "s2", "author_id": author.id, "voter_id": fan.id, "on": True,
                                             "is_reply": True})
    assert api.breakdown(db, author.id)["post"] == 1 and api.breakdown(db, author.id)["comment"] == 1
    events.publish(db, "feed.like_changed", {"status_id": "s1", "voter_id": fan.id, "on": False})  # unlike: no author
    assert api.breakdown(db, author.id)["post"] == 0


def test_rank_up_from_votes_notifies(db, make_user, monkeypatch):
    seen: list[str] = []
    real = events.publish
    monkeypatch.setattr(events, "publish", lambda d, t, p=None: (seen.append(t), real(d, t, p))[1])
    author = make_user()
    for v in _old(db, *[make_user() for _ in range(15)]):
        _vote(db, v, author, "q1")
    assert seen.count("reputation.rank_changed") == 1


def test_awards_add_awardee_and_awarder_radiants(client, db, make_user):
    giver, rec = make_user(), make_user()
    r = client.post("/v1/reputation/awards", json={"kind": "peer", "receiver_id": rec.id, "target_kind": "post",
                                                   "target_id": "q1"}, headers=auth(giver))
    assert r.status_code == 200, r.text
    assert api.breakdown(db, rec.id)["awardee"] == 5 and api.breakdown(db, giver.id)["awarder"] == 1


def test_profile_shows_post_and_comment_radiants_and_flair(client, db, make_user):
    author, viewer = make_user(), make_user()
    for v in _old(db, *[make_user() for _ in range(3)]):
        _vote(db, v, author, "a1", kind="post")
    db.commit()
    out = client.get(f"/v1/reputation/user/{author.id}", headers=auth(viewer)).json()
    assert out["radiants"] == {"post": 0, "comment": 3, "total": 3}
    fl = client.get(f"/v1/reputation/flair?ids={author.id},{viewer.id},nobody", headers=auth(viewer)).json()["items"]
    assert fl[author.id]["name"] == "Scholar · Rama" and fl["nobody"] is None
    client.put("/v1/reputation/settings", json={"rank_visibility": "private"}, headers=auth(author))
    fl = client.get(f"/v1/reputation/flair?ids={author.id}", headers=auth(viewer)).json()["items"]
    assert fl[author.id] is None
    me = client.get("/v1/reputation/me", headers=auth(author)).json()
    assert me["radiants"]["comment"] == 3


def test_erasure_removes_items_and_votes(db, make_user):
    author, v = make_user(), _old(db, make_user())[0]
    _vote(db, v, author)
    other = make_user()
    _vote(db, v, other, "q2")
    service.delete_user_data(db, v.id)  # the voter leaves: their votes go
    assert api.radiants(db, other.id) == 0
    _vote(db, _old(db, make_user())[0], author, "q3")
    service.delete_user_data(db, author.id)
    assert karma.breakdown(db, author.id) == {"post": 0, "comment": 0}


def test_home_like_route_earns_the_author_a_radiant(client, db, social, make_user):
    author, fan = make_user("Author"), make_user("Fan")
    _old(db, fan)
    db.commit()
    sid = social.post_status(author.mastodon_account_id, "lichen symbiosis", "public")
    assert client.post(f"/v1/feed/posts/{sid}/like", headers=auth(fan)).status_code == 200
    assert api.breakdown(db, author.id)["post"] == 1
    assert client.delete(f"/v1/feed/posts/{sid}/like", headers=auth(fan)).status_code == 200
    assert api.breakdown(db, author.id)["post"] == 0
