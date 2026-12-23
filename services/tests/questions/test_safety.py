"""Privacy and safety rules of Questions: younger members, blocks, mutes, audiences, anonymity, bans, erasure,
reports, moderator removal, who may use it at all, and the launch release list."""
from __future__ import annotations

import pytest

from agora.core import groups
from agora.core.models import User
from agora.modules.moderation import service as mod_service
from tests.conftest import auth
from tests.questions.helpers import BASE, answer, ask, connect, get, listing, notes, teen


@pytest.fixture(autouse=True)
def _open_from_13(monkeypatch):
    """This file is about younger (13-17) members, who are members only while the minimum age is 13 (default 18)."""
    monkeypatch.setenv("AGORA_MIN_AGE", "13")


# ---------------------------------------------------------------- younger members (13-17)
def test_adult_strangers_never_see_a_younger_members_question(client, db, make_user):
    kid, adult = teen(make_user), make_user("Adult")
    q = ask(client, kid)
    assert listing(client, adult) == []
    get(client, adult, q["id"], expect=404)
    answer(client, adult, q["id"], expect=404)
    sim = client.get(f"{BASE}/similar", params={"title": q["title"]}, headers=auth(adult)).json()["items"]
    assert sim == []
    r = client.get("/v1/search", params={"q": "kelp bleaching", "type": "questions"}, headers=auth(adult)).json()
    assert r["results"] == []


def test_younger_members_see_each_other_and_connected_adults(client, db, make_user):
    kid, other_kid, mentor = teen(make_user), teen(make_user, "Teen 2"), make_user("Mentor")
    connect(db, kid, mentor)
    q = ask(client, kid)
    assert [x["id"] for x in listing(client, other_kid)] == [q["id"]]
    answer(client, mentor, q["id"])
    assert get(client, other_kid, q["id"])["answer_count"] == 1


def test_younger_member_reads_adult_questions_but_cannot_answer_a_stranger(client, db, make_user):
    adult, kid = make_user("Adult"), teen(make_user)
    q = ask(client, adult)
    page = get(client, kid, q["id"])
    assert page["can"]["answer"] is False
    r = client.post(f"{BASE}/{q['id']}/posts", json={"body": "hello"}, headers=auth(kid))
    assert r.status_code == 403 and r.json()["detail"] == "you can't post in this thread"
    assert client.put(f"{BASE}/{q['id']}/vote", json={"value": 1}, headers=auth(kid)).status_code == 200


def test_younger_members_answer_is_hidden_from_adult_strangers_and_never_notifies_them(client, db, make_user):
    kid, mentor, stranger = teen(make_user), make_user("Mentor"), make_user("Stranger")
    connect(db, kid, mentor)
    q = ask(client, mentor)
    client.put(f"{BASE}/{q['id']}/follow", json={"on": True}, headers=auth(stranger))
    answer(client, kid, q["id"], body="My school lab used less light.")
    assert get(client, mentor, q["id"])["answers"][0]["body"] == "My school lab used less light."
    assert get(client, stranger, q["id"])["answers"] == []
    assert notes(db, stranger) == [] and len(notes(db, mentor)) == 1


# ---------------------------------------------------------------- blocks, mutes, muted words
def test_blocks_hide_both_ways_and_stop_answers(client, db, make_user):
    a, b = make_user(), make_user()
    q = ask(client, a)
    mod_service.block(db, a.id, b.id)
    db.commit()
    get(client, b, q["id"], expect=404)
    assert listing(client, b) == []
    q2 = ask(client, b, title="Anyone have a spare spectrophotometer cuvette?")
    get(client, a, q2["id"], expect=404)


def test_blocked_answerer_disappears_with_their_subtree(client, db, make_user):
    a, b, c = make_user(), make_user(), make_user()
    q = ask(client, a)
    post = answer(client, b, q["id"])["answers"][0]
    answer(client, c, q["id"], body="Agreed with this", parent_id=post["id"])
    mod_service.block(db, a.id, b.id)
    db.commit()
    assert get(client, a, q["id"])["answers"] == []
    assert len(get(client, c, q["id"])["answers"][0]["replies"]) == 1


def test_mutes_and_muted_words_hide_only_for_that_member(client, db, make_user):
    from agora.modules.moderation import safety

    a, b, c = make_user(), make_user(), make_user()
    q = ask(client, a, title="Is the spirulina contamination test reliable?")
    safety.mute(db, b.id, a.id)
    safety.add_muted_word(db, c.id, "spirulina")
    db.commit()
    assert listing(client, b) == [] and listing(client, c) == []
    assert get(client, c, q["id"])["id"] == q["id"]  # a direct link still opens: muted words only filter lists
    assert len(listing(client, make_user())) == 1


# ---------------------------------------------------------------- audiences
def test_connections_audience(client, db, make_user):
    a, friend, stranger = make_user(), make_user(), make_user()
    connect(db, a, friend)
    q = ask(client, a, audience="connections")
    assert [x["id"] for x in listing(client, friend)] == [q["id"]]
    assert listing(client, stranger) == []
    get(client, stranger, q["id"], expect=404)


def test_group_audience(client, db, make_user):
    a, member, outsider = make_user(), make_user(), make_user()
    g = groups.create_group(db, "Kelp Lab", a.id, member_ids=[member.id])
    db.commit()
    q = ask(client, a, audience="group", group_id=g.id)
    assert q["group"] == {"id": g.id, "name": "Kelp Lab"}
    assert [x["id"] for x in listing(client, member, group_id=g.id)] == [q["id"]]
    assert [x["id"] for x in listing(client, member)] == [q["id"]]
    assert listing(client, outsider) == []
    r = client.get(BASE, params={"group_id": g.id}, headers=auth(outsider))
    assert r.status_code == 404
    ask(client, outsider, audience="group", group_id=g.id, expect=404)


# ---------------------------------------------------------------- anonymity
def test_anonymous_question_and_answer_hide_the_author_from_everyone_else(client, db, make_user):
    a, b, c = make_user("Secret Asker"), make_user("Secret Helper"), make_user()
    q = ask(client, a, anonymous=True)
    assert q["author"]["user_id"] == a.id and q["author"]["mine"] is True
    seen = get(client, c, q["id"])
    assert seen["author"] == {"user_id": None, "display_name": "Anonymous member", "anonymous": True, "mine": False}
    answer(client, b, q["id"], anonymous=True)
    page = get(client, c, q["id"])
    assert page["answers"][0]["author"]["user_id"] is None and "Secret" not in str(page)
    assert "Secret" not in str(listing(client, c))
    n = notes(db, a)[0]
    assert "Secret" not in (n.title + n.body + str(n.data))


# ---------------------------------------------------------------- bans and erasure
def test_banned_authors_disappear(client, db, make_user):
    a, b = make_user(), make_user()
    q = ask(client, a)
    db.get(User, a.id).status = "banned"
    db.commit()
    get(client, b, q["id"], expect=404)
    assert listing(client, b) == []


def test_erasure_removes_text_and_keeps_other_peoples_answers(client, db, make_user):
    from agora.modules.account import erasure
    from agora.modules.questions.models import Question, QuestionPost

    a, b = make_user(), make_user()
    q = ask(client, a, title="Erase me please, kelp bleaching")
    lone = ask(client, a, title="A lonely question with no answers")
    answer(client, b, q["id"])
    answer(client, a, q["id"], body="my own answer")
    client.put(f"{BASE}/{q['id']}/vote", json={"value": 1}, headers=auth(b))
    erasure.start(db, a.id)
    db.commit()
    db.expire_all()
    row = db.get(Question, q["id"])
    assert row.author_id is None and row.title == "" and row.status == "deleted"
    assert db.get(Question, lone["id"]) is None
    assert all(p.body == "" for p in db.query(QuestionPost).filter(QuestionPost.author_id.is_(None)))
    page = get(client, b, q["id"])
    assert page["title"] == "[deleted]" and [x["mine"] for x in page["answers"]] == [True]


def test_export_holds_everything_the_member_wrote(client, db, make_user):
    from agora.modules.questions import api

    a, b = make_user(), make_user()
    q = ask(client, a, anonymous=True)
    answer(client, b, q["id"])
    out = api.export_user_data(db, a.id)
    assert out["questions"][0]["anonymous"] is True and out["following"] == [q["id"]]
    assert api.export_user_data(db, b.id)["posts"][0]["question_id"] == q["id"]


# ---------------------------------------------------------------- reports and moderators
def test_report_binds_the_real_author_even_when_anonymous(client, db, make_user):
    from agora.modules.moderation.models import Report

    a, b, outsider = make_user(), make_user(), make_user()
    group = groups.create_group(db, "Kelp Lab", a.id, member_ids=[b.id])
    db.commit()
    q = ask(client, a, anonymous=True, audience="group", group_id=group.id)
    r = client.post(f"{BASE}/{q['id']}/report", json={"reason": "harassment"}, headers=auth(b))
    assert r.status_code == 201
    assert db.get(Report, r.json()["report_id"]).target_user_id == a.id
    # Nobody can report what they cannot see (and so learn that it exists).
    assert client.post(f"{BASE}/{q['id']}/report", json={"reason": "spam"}, headers=auth(outsider)).status_code == 404
    post = answer(client, b, q["id"])["answers"][0]
    r = client.post(f"{BASE}/posts/{post['id']}/report", json={"reason": "spam"}, headers=auth(a))
    assert db.get(Report, r.json()["report_id"]).target_user_id == b.id


def test_moderator_removal_hides_content_except_from_its_author(client, db, make_user):
    a, b = make_user(), make_user()
    mod = make_user("Mod", is_admin=True)
    q = ask(client, a)
    reason = "Direct incitement to violence (rule 1)"
    assert client.post(f"{BASE}/staff/question/{q['id']}", json={"removed": True, "reason": reason},
                       headers=auth(b)).status_code == 403
    r = client.post(f"{BASE}/staff/question/{q['id']}", json={"removed": True, "reason": reason},
                    headers=auth(mod, "moderator"))
    assert r.status_code == 200, r.text
    get(client, b, q["id"], expect=404)
    mine = get(client, a, q["id"])
    assert mine["status"] == "removed" and mine["removed_reason"] == reason and mine["can"]["answer"] is False
    view = client.get(f"{BASE}/staff/question/{q['id']}", headers=auth(mod, "moderator")).json()
    assert view["author_id"] == a.id and view["status"] == "removed"
    client.post(f"{BASE}/staff/question/{q['id']}", json={"removed": False, "reason": "Appeal accepted on review"},
                headers=auth(mod, "moderator"))
    assert get(client, b, q["id"])["status"] == "open"


# ---------------------------------------------------------------- who may use it
def test_agents_and_members_without_the_age_check_are_refused(client, db, make_user):
    unchecked = make_user(adult_confirmed=False, age_checked=False)
    assert client.get(BASE, headers=auth(unchecked)).status_code == 403
    owner = make_user()
    bot = make_user("Bot", is_agent=True, owner_user_id=owner.id)
    assert client.get(BASE, headers=auth(bot)).status_code == 403
    assert client.get(BASE).status_code == 401


def test_text_filter_and_rate_limit(client, db, make_user, monkeypatch):
    from agora.modules.questions import service

    a = make_user()
    ask(client, a, title="Contact me elsewhere about this please", body="dm me on telegram @someone1 or a@b.org",
        expect=400)
    monkeypatch.setitem(service.LIMITS, "ask", (2, 3600))
    ask(client, a, title="First question about kelp bleaching")
    ask(client, a, title="Second question about kelp bleaching")
    ask(client, a, title="Third question about kelp bleaching", expect=400)


def test_questions_is_in_the_launch_core(client, db, make_user, monkeypatch):
    from agora.core import release

    manifest = release._read_manifest(release.manifest_path())
    assert manifest["modules"]["questions"]["channel"] == "core"
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "launch")
    a = make_user()
    r = client.get("/v1/features", headers=auth(a))
    assert r.status_code == 200 and "questions" in str(r.json())


def test_a_connections_only_question_cannot_be_anonymous(client, db, make_user):
    # Dropping one connection and reloading would show which anonymous question vanished, naming the asker (review 2).
    a, b = make_user(), make_user()
    connect(db, a, b)
    r = client.post(BASE, json={"title": "How do you stop kelp from bleaching in tanks?", "body": "x" * 30,
                                "anonymous": True, "audience": "connections"}, headers=auth(a))
    assert r.status_code == 400 and "anonymous" in r.text
    assert ask(client, a, audience="connections")["anonymous"] is False
    assert ask(client, a, anonymous=True)["anonymous"] is True
