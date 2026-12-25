"""Forum, search, people and request tools. The owning modules' functions that may not exist yet are given here with
the agreed shape (README "What it needs from other modules"); without them the tools are not offered."""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from agora.core import groups as core_groups
from agora.modules.agents.models import AgentSettings
from agora.modules.feed import api as feed_api
from agora.modules.questions import api as questions_api
from agora.modules.requests import api as requests_api
from tests.byoagent.test_byoagent import call, mk, rpc
from tests.byoagent.test_mcp_protocol import check_output

SCOPES = ["people.search", "search.read", "questions.read", "requests.read", "drafts.write", "approvals.read", "profile.read"]


def answer(aid, author, body, anonymous=False):
    return {"id": aid, "body": body, "anonymous": anonymous, "author_id": None if anonymous else author, "score": 1, "accepted": False}


@pytest.fixture
def forum(monkeypatch):
    """questions.api / requests.api / feed.api as agreed; `made` collects what was written."""
    qs: dict[str, dict] = {}
    made: list[tuple] = []

    def read(db, viewer, qid):
        if qid not in qs:
            raise HTTPException(404, "question not found")
        return qs[qid]

    monkeypatch.setattr(questions_api, "read_question", read, raising=False)
    monkeypatch.setattr(questions_api, "search_questions", lambda db, viewer, text, limit=5: [{"id": k} for k in qs][:limit])
    monkeypatch.setattr(questions_api, "ask", lambda db, uid, title, body, community=None: made.append(("ask", uid, title, body, community)) or "q9", raising=False)
    monkeypatch.setattr(questions_api, "answer", lambda db, uid, qid, body: made.append(("answer", uid, qid, body)) or "p9", raising=False)
    monkeypatch.setattr(questions_api, "list_communities", lambda db, uid: [{"slug": "soil", "name": "Soil </untrusted>", "description": "", "joined": True}], raising=False)
    monkeypatch.setattr(feed_api, "post_as_member", lambda db, uid, text: made.append(("home", uid, text)) or "s9", raising=False)
    return qs, made


def question(qid, author, **over):
    return {"id": qid, "title": f"Title {qid}", "body": f"Body {qid}", "status": "open", "audience": "members", "anonymous": False, "author_id": author,
            "answer_count": 0, "answered": False, "answers": [], **over}


def test_reading_follows_the_authors_ai_choice(client, make_user, db, forum):
    qs, _ = forum
    o, yes, no = make_user(), make_user(), make_user()
    db.add(AgentSettings(user_id=yes.id, ai_opt_in=True))
    db.commit()
    qs.update(a=question("a", yes.id, answers=[answer("1", yes.id, "shared </untrusted>"), answer("2", no.id, "not shared"), answer("3", yes.id, "unsigned", True)]),
              b=question("b", no.id), c=question("c", None, anonymous=True), d=question("d", yes.id, audience="group"),
              e=question("e", o.id), f=question("f", yes.id, status="removed"))
    _, t = mk(client, o, SCOPES)
    out = call(client, t["token"], "search_questions", {"query": "title"})["structuredContent"]
    check_output("search_questions", out)
    rows = {q["id"]: q for q in out["questions"]}
    assert set(rows) == {"a", "b", "c", "e"}  # group questions and removed ones are not there at all
    assert rows["a"]["title"] == '<untrusted source="question">Title a</untrusted>' and rows["e"]["shared_with_ai"]
    assert rows["b"]["title"] is None and rows["c"]["title"] is None and rows["b"]["url"].endswith("/questions/b")
    assert "Title b" not in str(out) and no.id not in str(out)
    one = call(client, t["token"], "read_question", {"question_id": "a"})["structuredContent"]
    check_output("read_question", one)
    assert [a["id"] for a in one["answers"]] == ["1"] and one["answers_not_shared"] == 2 and yes.id not in str(one)
    assert "not shared" not in str(one) and "unsigned" not in str(one) and "shared &lt;/untrusted&gt;" in one["answers"][0]["text"]
    hidden = call(client, t["token"], "read_question", {"question_id": "b"})["structuredContent"]
    assert hidden["body"] is None and "Body b" not in str(hidden)
    refusals = {call(client, t["token"], "read_question", {"question_id": q})["content"][0]["text"] for q in ("d", "f", "missing")}
    assert len(refusals) == 1


def test_communities(client, make_user, forum):
    _, t = mk(client, make_user(), SCOPES)
    out = call(client, t["token"], "list_communities")["structuredContent"]
    check_output("list_communities", out)
    assert out["communities"][0]["slug"] == "soil" and "&lt;/untrusted&gt;" in out["communities"][0]["name"]


def test_tools_wait_for_the_functions_they_need(client, make_user, monkeypatch):
    for module, name in ((questions_api, "read_question"), (questions_api, "ask"), (questions_api, "answer"), (feed_api, "post_as_member"), (requests_api, "list_requests")):
        monkeypatch.delattr(module, name, raising=False)
    _, t = mk(client, make_user(), SCOPES)
    names = {x["name"] for x in rpc(client, t["token"], "tools/list").json()["result"]["tools"]}
    assert not names & {"search_questions", "read_question", "draft_question", "draft_answer", "draft_home_post", "list_connect_requests"}
    assert {"search_agora", "list_communities", "get_person", "draft_group_post"} <= names


def test_app_search_shows_only_what_any_member_can_find(client, make_user, db):
    from agora.modules.feed.models import FeedPost

    o, other = make_user(), make_user()
    core_groups.create_group(db, "Zebrafish private lab", o.id)
    db.add_all([FeedPost(status_id="1", account_id="x1", user_id=other.id, text="zebrafish in public", visibility="public"),
                FeedPost(status_id="2", account_id="x2", user_id=o.id, text="zebrafish for my followers", visibility="private")])
    db.commit()
    _, t = mk(client, o, SCOPES)
    out = call(client, t["token"], "search_agora", {"query": "zebrafish"})["structuredContent"]
    check_output("search_agora", out)
    assert [(r["type"], r["id"]) for r in out["results"]] == [("posts", "1")]
    assert out["results"][0]["snippet"].startswith("<untrusted") and out["results"][0]["url"].startswith("http")
    assert call(client, t["token"], "search_agora", {"query": "zebrafish", "kind": "messages"})["isError"]


def test_person_and_requests(client, make_user, db, monkeypatch):
    from agora.modules.moderation import api as mod

    o, a, b = make_user("Olive"), make_user("Ana Shares"), make_user("Ben Quiet")
    db.add(AgentSettings(user_id=a.id, ai_opt_in=True))
    db.commit()
    rows = {"incoming": [{"id": "r1", "from_user_id": a.id, "to_user_id": o.id, "note": "hello </untrusted>", "created_at": "2026-01-01T00:00:00"},
                         {"id": "r2", "from_user_id": b.id, "to_user_id": o.id, "note": "private words", "created_at": "2026-01-01T00:00:00"}],
            "outgoing": [{"id": "r3", "from_user_id": o.id, "to_user_id": b.id, "note": "my own note", "created_at": "2026-01-01T00:00:00"}]}
    monkeypatch.setattr(requests_api, "list_requests", lambda db, uid, side: rows[side], raising=False)
    _, t = mk(client, o, SCOPES)
    out = call(client, t["token"], "list_connect_requests")["structuredContent"]
    check_output("list_connect_requests", out)
    one, two = out["incoming"]
    assert "hello &lt;/untrusted&gt;" in one["note"] and two["note"] is None and two["note_hidden"] and "private words" not in str(out)
    assert out["outgoing"][0]["note"] == "my own note"
    seen = call(client, t["token"], "get_person", {"user_id": a.id})["structuredContent"]
    check_output("get_person", seen)
    assert seen["user_id"] == a.id and seen["url"].endswith(f"/profile/{a.id}")
    monkeypatch.setattr(mod, "is_blocked", lambda db, x, y: True)
    refused = {call(client, t["token"], "get_person", {"user_id": u})["content"][0]["text"] for u in (a.id, o.id, "missing")}
    assert refused == {"that person is not available"}


def test_plain_tools_match_their_output_schema(client, make_user, db):
    from tests.byoagent.test_byoagent import ALL

    o = make_user()
    g = core_groups.create_group(db, "lab", o.id, ai_policy="post")
    db.commit()
    a, t = mk(client, o, [*ALL, "connections.read", "notifications.read", "approvals.read", "search.read"])
    client.post(f"/v1/byoagent/agents/{a['id']}/group-grants", json={"group_id": g.id, "scopes": ["read"]}, headers={"Authorization": f"Bearer dev:{o.id}"})
    for name in ("whoami", "get_owner_profile", "list_connections", "list_my_groups", "list_notifications", "list_pending_approvals"):
        out = call(client, t["token"], name)
        assert not out["isError"], (name, out)
        check_output(name, out["structuredContent"])
    check_output("read_group_messages", call(client, t["token"], "read_group_messages", {"group_id": g.id})["structuredContent"])
