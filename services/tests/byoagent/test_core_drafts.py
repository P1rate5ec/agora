"""Forum, request and Home tools against the real questions, requests and feed modules."""
from __future__ import annotations

from agora.modules.agents.models import AgentSettings
from agora.modules.questions import api as questions_api
from agora.modules.requests import api as requests_api
from tests.byoagent.test_byoagent import call, mk
from tests.byoagent.test_mcp_protocol import check_output
from tests.conftest import auth

SCOPES = ["questions.read", "requests.read", "drafts.write", "approvals.read"]


def test_forum_round_trip(client, make_user, db):
    o, yes, no = make_user(), make_user(), make_user()
    db.add(AgentSettings(user_id=yes.id, ai_opt_in=True))
    db.commit()

    def ask(user, title, **over):
        r = client.post("/v1/questions", json={"title": title, "body": "Some details", **over}, headers=auth(user))
        assert r.status_code == 201, r.text
        return r.json()["id"]

    shown, quiet = ask(yes, "How deep do maize roots grow?"), ask(no, "Do maize roots branch in clay?")
    unsigned = ask(yes, "Is maize root data unreliable?", anonymous=True)
    circle = ask(yes, "Maize question for my connections", audience="connections")
    client.post(f"/v1/questions/{shown}/posts", json={"body": "About a metre"}, headers=auth(yes))
    client.post(f"/v1/questions/{shown}/posts", json={"body": "Unsigned words", "anonymous": True}, headers=auth(yes))
    _, t = mk(client, o, SCOPES)
    out = call(client, t["token"], "search_questions", {"query": "maize"})["structuredContent"]
    check_output("search_questions", out)
    rows = {q["id"]: q["title"] for q in out["questions"]}
    assert set(rows) == {shown, quiet, unsigned} and rows[shown] and rows[quiet] is None and rows[unsigned] is None and circle not in str(out)
    one = call(client, t["token"], "read_question", {"question_id": shown})["structuredContent"]
    assert len(one["answers"]) == 1 and one["answers_not_shared"] == 1 and "Unsigned" not in str(one)
    assert call(client, t["token"], "read_question", {"question_id": circle})["isError"]
    assert not call(client, t["token"], "list_communities")["isError"]

    d = call(client, t["token"], "draft_answer", {"question_id": shown, "text": "Up to two metres"})["structuredContent"]["approval_id"]
    row = client.get("/v1/byoagent/approvals", headers=auth(o)).json()[0]
    assert row["context"]["title"] == "How deep do maize roots grow?"
    assert client.post(f"/v1/byoagent/approvals/{d}/approve", json={"text": "Up to 2 m in sand"}, headers=auth(o)).status_code == 200
    mine = questions_api.read_question(db, yes.id, shown)["answers"]
    assert any(a["body"].startswith("Up to 2 m in sand") and a["author_id"] == o.id and "Drafted with AI" in a["body"] for a in mine)
    d = call(client, t["token"], "draft_question", {"title": "Which soils suit maize best?", "body": "Asking for a trial"})["structuredContent"]["approval_id"]
    r = client.post(f"/v1/byoagent/approvals/{d}/approve", headers=auth(o))
    assert r.status_code == 200, r.text
    assert any(q["title"] == "Which soils suit maize best?" for q in client.get("/v1/questions?scope=mine", headers=auth(o)).json()["items"])
    d = call(client, t["token"], "draft_question", {"title": "Which soils suit wheat best?"})["structuredContent"]["approval_id"]
    r = client.post(f"/v1/byoagent/approvals/{d}/approve", json={"text": "Too short"}, headers=auth(o))
    assert r.status_code == 400 and "at least 10 characters" in r.json()["detail"]
    assert [x["id"] for x in client.get("/v1/byoagent/approvals", headers=auth(o)).json()] == [d]


def test_requests_both_ways(client, make_user, db):
    o, a, b = make_user(), make_user(), make_user()
    requests_api.create_request(db, a.id, o.id, "hello from a")
    requests_api.create_request(db, o.id, b.id, "hello to b")
    db.commit()
    _, t = mk(client, o, SCOPES)
    out = call(client, t["token"], "list_connect_requests")["structuredContent"]
    check_output("list_connect_requests", out)
    assert [r["user_id"] for r in out["incoming"]] == [a.id] and out["incoming"][0]["note_hidden"] and out["outgoing"][0]["note"] == "hello to b"


def test_home_post(client, make_user, db, social):
    o = make_user()
    o.mastodon_account_id = "77"
    db.commit()
    _, t = mk(client, o, SCOPES)
    d = call(client, t["token"], "draft_home_post", {"text": "Our maize trial starts"})["structuredContent"]["approval_id"]
    r = client.post(f"/v1/byoagent/approvals/{d}/approve", headers=auth(o))
    assert r.status_code == 200, r.text
    assert "Our maize trial starts" in str(getattr(social, "statuses", "")) + str(vars(social))
