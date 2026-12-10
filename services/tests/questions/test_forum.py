"""The forum loop: ask, find, answer, reply, vote, accept, follow, edit, close, delete."""
from __future__ import annotations

from tests.conftest import auth
from tests.questions.helpers import BASE, answer, ask, get, listing, notes, set_fields


def test_ask_then_answer_then_accept(client, db, make_user):
    asker, helper = make_user("Asker"), make_user("Helper")
    q = ask(client, asker, fields=["Marine biology", "marine biology", "  Phycology "], tags=["Kelp", "algae culture"])
    assert q["fields"] == ["Marine biology", "Phycology"] and q["tags"] == ["kelp", "algae-culture"]
    assert q["following"] is True and q["mine"] is True and q["can"]["answer"] is True
    out = answer(client, helper, q["id"])
    a = out["answers"][0]
    assert a["author"]["display_name"] == "Helper" and a["mine"] is True
    assert a["can"]["accept"] is False and a["can"]["vote"] is False and a["can"]["edit"] is True
    page = get(client, asker, q["id"])
    assert page["answer_count"] == 1 and page["answers"][0]["can"]["accept"] is True
    assert page["answers"][0]["can"]["vote"] is True and page["answers"][0]["can"]["edit"] is False
    r = client.put(f"{BASE}/{q['id']}/accept", json={"post_id": a["id"]}, headers=auth(asker))
    assert r.status_code == 200 and r.json()["answers"][0]["accepted"] is True and r.json()["answered"] is True
    assert [n.kind for n in notes(db, asker)] == ["questions.answer"]
    assert [n.kind for n in notes(db, helper)] == ["questions.accepted"]
    # Notifications quote neither the answer nor its author; the title is the question's.
    n = notes(db, asker)[0]
    assert "iodine" not in (n.title + n.body) and "Helper" not in (n.title + n.body)


def test_only_the_asker_accepts_and_only_answers(client, db, make_user):
    asker, helper, other = make_user(), make_user(), make_user()
    q = ask(client, asker)
    a = answer(client, helper, q["id"])["answers"][0]
    r = client.put(f"{BASE}/{q['id']}/accept", json={"post_id": a["id"]}, headers=auth(other))
    assert r.status_code == 404
    reply = answer(client, other, q["id"], body="Which strain?", parent_id=a["id"])
    rid = reply["answers"][0]["replies"][0]["id"]
    r = client.put(f"{BASE}/{q['id']}/accept", json={"post_id": rid}, headers=auth(asker))
    assert r.status_code == 400


def test_threaded_replies_nest_and_cap_depth(client, db, make_user):
    a, b = make_user(), make_user()
    q = ask(client, a)
    parent = answer(client, b, q["id"])["answers"][0]["id"]
    for i in range(10):
        page = answer(client, a if i % 2 == 0 else b, q["id"], body=f"reply {i}", parent_id=parent)
        parent = page["post_id"]
    node, depth = page["answers"][0], 0
    while node["replies"]:
        node, depth = node["replies"][0], depth + 1
    assert depth == 8  # replies past depth 8 attach next to their parent instead of nesting further
    on_question = answer(client, b, q["id"], body="Is this seawater or artificial?", kind="reply")
    assert on_question["replies"][0]["kind"] == "reply" and on_question["answer_count"] == 1


def test_reply_notifies_parent_author_and_answer_notifies_followers(client, db, make_user):
    asker, helper, fan = make_user(), make_user(), make_user()
    q = ask(client, asker)
    assert client.put(f"{BASE}/{q['id']}/follow", json={"on": True}, headers=auth(fan)).json()["following"] is True
    a = answer(client, helper, q["id"])["answers"][0]
    answer(client, asker, q["id"], body="Thanks, which iodine source?", parent_id=a["id"])
    assert [n.kind for n in notes(db, fan)] == ["questions.answer"]
    assert [n.kind for n in notes(db, helper)] == ["questions.reply"]
    client.put(f"{BASE}/{q['id']}/follow", json={"on": False}, headers=auth(fan))
    answer(client, helper, q["id"], body="A second answer")
    assert len(notes(db, fan)) == 1


def test_votes_are_one_per_member_and_never_on_your_own(client, db, make_user):
    a, b, c = make_user(), make_user(), make_user()
    q = ask(client, a)
    assert client.put(f"{BASE}/{q['id']}/vote", json={"value": 1}, headers=auth(a)).status_code == 403
    for _ in range(3):
        assert client.put(f"{BASE}/{q['id']}/vote", json={"value": 1}, headers=auth(b)).json()["score"] == 1
    assert client.put(f"{BASE}/{q['id']}/vote", json={"value": -1}, headers=auth(c)).json()["score"] == 0
    assert client.put(f"{BASE}/{q['id']}/vote", json={"value": 0}, headers=auth(c)).json()["score"] == 1
    assert client.put(f"{BASE}/{q['id']}/vote", json={"value": 5}, headers=auth(c)).status_code == 422
    post = answer(client, b, q["id"])["answers"][0]
    assert client.put(f"{BASE}/posts/{post['id']}/vote", json={"value": 1}, headers=auth(c)).json()["score"] == 1
    assert get(client, c, q["id"])["answers"][0]["my_vote"] == 1


def test_list_sorts_filters_and_search(client, db, make_user):
    a, b = make_user(), make_user()
    set_fields(db, b, ["Chemistry"])
    q1 = ask(client, a, title="Which catalyst works for room temperature ammonia?", fields=["Chemistry"], tags=["catalysis"])
    q2 = ask(client, a, title="Best open dataset of kelp forest temperatures?", fields=["Ecology"], tags=["data"])
    answer(client, b, q2["id"])
    client.put(f"{BASE}/{q1['id']}/vote", json={"value": 1}, headers=auth(b))
    assert [x["id"] for x in listing(client, b, sort="active")] == [q2["id"], q1["id"]]  # q2 answered last
    assert [x["id"] for x in listing(client, b, sort="new")] == [q2["id"], q1["id"]]
    assert [x["id"] for x in listing(client, b, sort="top")][0] == q1["id"]
    assert [x["id"] for x in listing(client, b, sort="unanswered")] == [q1["id"]]
    assert [x["id"] for x in listing(client, b, scope="my_fields")] == [q1["id"]]
    assert [x["id"] for x in listing(client, b, field="ecology")] == [q2["id"]]
    assert [x["id"] for x in listing(client, b, tag="catalysis")] == [q1["id"]]
    assert [x["id"] for x in listing(client, b, q="kelp temperatures")] == [q2["id"]]
    assert [x["id"] for x in listing(client, b, q="100%_")] == []
    assert [x["id"] for x in listing(client, a, scope="mine")] == [q2["id"], q1["id"]]
    assert [x["id"] for x in listing(client, b, scope="following")] == []
    r = client.get(BASE, params={"scope": "my_fields"}, headers=auth(a))
    assert r.json() == {"items": [], "next_cursor": None, "needs_fields": True}
    topics = client.get(f"{BASE}/topics", headers=auth(b)).json()
    assert topics["my_fields"] == ["chemistry"] and set(topics["tags"]) == {"catalysis", "data"}
    assert [x["id"] for x in listing(client, b, scope="home")] == [q1["id"]]


def test_pagination_cursor(client, db, make_user):
    a, b = make_user(), make_user()
    for i in range(5):
        ask(client, a, title=f"Question number {i} about sequencing depth")
    r = client.get(BASE, params={"limit": 2}, headers=auth(b)).json()
    assert len(r["items"]) == 2 and r["next_cursor"] == 2
    r2 = client.get(BASE, params={"limit": 2, "cursor": 4}, headers=auth(b)).json()
    assert len(r2["items"]) == 1 and r2["next_cursor"] is None


def test_similar_questions_and_global_search(client, db, make_user):
    a, b = make_user(), make_user()
    q = ask(client, a, title="How do you stop kelp from bleaching in tanks?")
    sim = client.get(f"{BASE}/similar", params={"title": "kelp bleaching under LED tanks"}, headers=auth(b)).json()
    assert [x["id"] for x in sim["items"]] == [q["id"]]
    r = client.get("/v1/search", params={"q": "kelp bleaching", "type": "questions"}, headers=auth(b)).json()
    assert r["results"][0]["url"] == f"/questions/{q['id']}" and r["counts"]["questions"] == 1
    assert "questions" in client.get("/v1/search", params={"q": "kelp"}, headers=auth(b)).json()["counts"]


def test_edit_close_and_delete(client, db, make_user):
    a, b = make_user(), make_user()
    q = ask(client, a)
    r = client.patch(f"{BASE}/{q['id']}", json={"body": "Edited: we fixed the pump.", "tags": ["pumps"]}, headers=auth(a))
    assert r.status_code == 200 and r.json()["edited_at"] and r.json()["tags"] == ["pumps"]
    assert client.patch(f"{BASE}/{q['id']}", json={"body": "x"}, headers=auth(b)).status_code == 404
    assert client.post(f"{BASE}/{q['id']}/close", json={"on": True}, headers=auth(a)).json()["status"] == "closed"
    answer(client, b, q["id"], expect=403)
    client.post(f"{BASE}/{q['id']}/close", json={"on": False}, headers=auth(a))
    post = answer(client, b, q["id"])["answers"][0]
    r = client.patch(f"{BASE}/posts/{post['id']}", json={"body": "Better answer"}, headers=auth(b))
    assert r.json()["answers"][0]["body"] == "Better answer"
    assert client.delete(f"{BASE}/posts/{post['id']}", headers=auth(a)).status_code == 404
    assert client.delete(f"{BASE}/posts/{post['id']}", headers=auth(b)).status_code == 204
    page = get(client, a, q["id"])
    assert page["answer_count"] == 0 and page["answers"] == []
    assert client.delete(f"{BASE}/{q['id']}", headers=auth(a)).status_code == 204
    get(client, a, q["id"], expect=404)  # no other visible answers: the question is gone for good


def test_deleted_question_with_answers_stays_for_those_who_answered(client, db, make_user):
    a, b, c = make_user(), make_user(), make_user()
    q = ask(client, a)
    answer(client, b, q["id"])
    client.delete(f"{BASE}/{q['id']}", headers=auth(a))
    page = get(client, b, q["id"])
    assert page["title"] == "[deleted]" and page["body"] == "" and page["answers"][0]["mine"] is True
    get(client, c, q["id"], expect=404)
    assert listing(client, b) == []


def test_validation(client, db, make_user):
    a = make_user()
    ask(client, a, title="short", expect=422)
    ask(client, a, title="A long enough title here", fields=["a", "b", "c", "d"], expect=422)
    ask(client, a, title="A long enough title here", audience="group", group_id="nope", expect=404)
    q = ask(client, a)
    answer(client, a, q["id"], body="   ", expect=400)
    answer(client, a, q["id"], body="x" * 2001, kind="reply", expect=400)
