"""Reddit-style behaviour (the founder 2026-12-10: "these should act like reddit"): Hot / New / Top (with a time window) /
Controversial, comment sorts (Best by Wilson lower bound), deep threads, communities you can join."""
from __future__ import annotations

from datetime import timedelta

from agora.core.ids import utcnow
from agora.modules.questions import ranking
from agora.modules.questions.models import Question
from tests.conftest import auth
from tests.questions.helpers import BASE, answer, ask, get, listing, set_fields


def _vote(client, users, url, value):
    for u in users:
        assert client.put(url, json={"value": value}, headers=auth(u)).status_code == 200


def test_ranking_formulas():
    now = utcnow()
    assert ranking.hot(10, now) > ranking.hot(2, now) > ranking.hot(0, now) > ranking.hot(-5, now)
    assert ranking.hot(1, now) == ranking.hot(0, now)  # as on Reddit: log10(1) = 0
    # Ten times the votes holds the same place 12.5 hours later.
    assert abs(ranking.hot(100, now) - ranking.hot(10, now + timedelta(seconds=45000))) < 1e-6
    assert ranking.best(5, 0) > ranking.best(50, 40) > ranking.best(0, 0)
    assert ranking.controversial(50, 50) > ranking.controversial(50, 5) > 0 == ranking.controversial(9, 0)
    assert ranking.slug("Marine Biology / Phycology") == "marine-biology-phycology"


def test_hot_beats_new_when_votes_pile_up(client, db, make_user):
    a = make_user()
    voters = [make_user() for _ in range(12)]
    old = ask(client, a, title="Older question with lots of votes on it")
    row = db.get(Question, old["id"])
    row.created_at = utcnow() - timedelta(hours=6)
    db.commit()
    new = ask(client, a, title="Brand new question with no votes yet")
    _vote(client, voters, f"{BASE}/{old['id']}/vote", 1)
    assert [x["id"] for x in listing(client, voters[0])] == [old["id"], new["id"]]  # hot is the default sort
    assert [x["id"] for x in listing(client, voters[0], sort="new")] == [new["id"], old["id"]]
    db.expire_all()
    row = db.get(Question, old["id"])
    assert row.score == 12 and row.ups == 12 and abs(row.hot - ranking.hot(12, row.created_at)) < 1e-6


def test_top_time_window_and_controversial(client, db, make_user):
    a = make_user()
    voters = [make_user() for _ in range(6)]
    last_year = ask(client, a, title="A classic question from last year")
    db.get(Question, last_year["id"]).created_at = utcnow() - timedelta(days=200)
    db.commit()
    fresh = ask(client, a, title="A fresh question asked this morning")
    split = ask(client, a, title="A question people disagree about")
    _vote(client, voters, f"{BASE}/{last_year['id']}/vote", 1)
    _vote(client, voters[:2], f"{BASE}/{fresh['id']}/vote", 1)
    _vote(client, voters[:3], f"{BASE}/{split['id']}/vote", 1)
    _vote(client, voters[3:], f"{BASE}/{split['id']}/vote", -1)
    me = voters[0]
    assert listing(client, me, sort="top")[0]["id"] == last_year["id"]
    assert [x["id"] for x in listing(client, me, sort="top", t="week")][0] == fresh["id"]
    assert last_year["id"] not in [x["id"] for x in listing(client, me, sort="top", t="month")]
    assert [x["id"] for x in listing(client, me, sort="controversial")] == [split["id"]]
    assert client.get(BASE, params={"t": "decade"}, headers=auth(me)).status_code == 400


def test_comment_sorts(client, db, make_user):
    a, b, c = make_user(), make_user(), make_user()
    voters = [make_user() for _ in range(6)]
    q = ask(client, a)
    first = answer(client, b, q["id"], body="First answer")["post_id"]
    loved = answer(client, c, q["id"], body="Second answer, everyone likes it")["post_id"]
    mixed = answer(client, b, q["id"], body="Third answer, divisive")["post_id"]
    _vote(client, voters[:3], f"{BASE}/posts/{loved}/vote", 1)
    _vote(client, voters[:4], f"{BASE}/posts/{mixed}/vote", 1)
    _vote(client, voters[4:], f"{BASE}/posts/{mixed}/vote", -1)

    def order(sort):
        r = client.get(f"{BASE}/{q['id']}", params={"sort": sort}, headers=auth(a))
        assert r.status_code == 200 and r.json()["comment_sort"] == sort
        return [x["id"] for x in r.json()["answers"]]

    assert order("best") == [loved, mixed, first]  # 3-0 is a surer bet than 4-2
    assert order("top") == [loved, mixed, first]
    assert order("new") == [mixed, loved, first]
    assert order("old") == [first, loved, mixed]
    assert order("controversial")[0] == mixed
    client.put(f"{BASE}/{q['id']}/accept", json={"post_id": first}, headers=auth(a))
    assert order("best")[0] == first  # the asker's pick stays pinned on top, like a stickied comment
    assert client.get(f"{BASE}/{q['id']}", params={"sort": "random"}, headers=auth(a)).status_code == 422
    assert "_ups" not in str(get(client, c, q["id"]))  # vote splits are never shown, only the score


def test_communities_join_and_home(client, db, make_user):
    a, me = make_user(), make_user()
    set_fields(db, me, ["Chemistry"])
    chem = ask(client, a, title="Which catalyst for room temperature ammonia?", fields=["Chemistry"])
    marine = ask(client, a, title="Kelp bleaching in tanks, any fixes?", fields=["Marine Biology"])
    ask(client, a, title="Unrelated question about telescopes", fields=["Astronomy"])
    assert chem["communities"] == [{"slug": "chemistry", "name": "Chemistry"}]
    assert [x["id"] for x in listing(client, me, scope="home")] == [chem["id"]]
    r = client.put(f"{BASE}/communities/Marine Biology/join", json={"on": True}, headers=auth(me))
    assert r.json() == {"slug": "marine-biology", "joined": True}
    assert {x["id"] for x in listing(client, me, scope="home")} == {chem["id"], marine["id"]}
    assert [x["id"] for x in listing(client, me, field="marine-biology")] == [marine["id"]]
    c = client.get(f"{BASE}/communities", headers=auth(me)).json()
    assert [(x["slug"], x["joined"], x["from_profile"]) for x in c["home"]] == [
        ("chemistry", False, True), ("marine-biology", True, False)]
    assert [x["slug"] for x in c["popular"]] == ["astronomy"] and "members" not in str(c)
    client.put(f"{BASE}/communities/marine-biology/join", json={"on": False}, headers=auth(me))
    assert [x["id"] for x in listing(client, me, scope="home")] == [chem["id"]]


def test_communities_count_only_what_the_viewer_can_see(client, db, make_user):
    kid, adult = make_user("Teen", age_checked=True, adult_confirmed=False), make_user()
    ask(client, kid, title="Secret teen question about chemistry homework", fields=["Teen Topic"])
    c = client.get(f"{BASE}/communities", headers=auth(adult)).json()
    assert "teen-topic" not in str(c)
