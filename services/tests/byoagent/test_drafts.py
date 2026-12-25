"""Every draft waits for its owner, who can edit it; approving does it once, as the member, or not at all."""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from agora.core import groups as core_groups
from agora.core.sideeffects import drain
from agora.modules.agents.models import AgentSettings, Approval
from agora.modules.questions import api as questions_api
from agora.modules.requests import api as requests_api
from tests.byoagent.test_byoagent import call, grant, mk
from tests.byoagent.test_mcp_protocol import check_output
from tests.byoagent.test_tools_forum import forum, question  # noqa: F401 - forum is a fixture
from tests.conftest import auth

SCOPES = ["drafts.write", "connect.draft", "approvals.read", "groups.read", "a2a.handshake"]
MARK = "(Drafted with AI, approved by the author)"


def draft(client, token, tool, args):
    out = call(client, token, tool, args)
    assert not out["isError"], out
    check_output(tool, out["structuredContent"])
    assert out["structuredContent"]["sent"] is False
    return out["structuredContent"]["approval_id"]


def waiting(client, owner):
    return client.get("/v1/byoagent/approvals", headers=auth(owner)).json()


def test_question_answer_and_home_post(client, make_user, db, forum):  # noqa: F811
    qs, made = forum
    o, other = make_user(), make_user()
    qs["q"] = question("q", other.id, title="Why?")
    a, t = mk(client, o, SCOPES)
    ask = draft(client, t["token"], "draft_question", {"title": "How deep do roots of maize go?", "body": "In clay.", "community": "soil"})
    ans = draft(client, t["token"], "draft_answer", {"question_id": "q", "text": "Because."})
    home = draft(client, t["token"], "draft_home_post", {"text": "A short update"})
    assert made == []
    rows = {r["id"]: r for r in waiting(client, o)}
    assert set(rows) == {ask, ans, home}
    assert rows[ask]["action_label"] == "Ask a question" and rows[ask]["text"] == "How deep do roots of maize go?\n\nIn clay."
    assert rows[ans]["context"]["title"] == "Why?" and rows[ans]["context"]["url"].endswith("/questions/q")
    assert all(r["editable"] and r["agent"] == {"name": "Scout", "is_external": True} and r["status"] == "pending" for r in rows.values())
    r = client.post(f"/v1/byoagent/approvals/{ask}/approve", json={"text": "How deep do maize roots go?\n\nIn sand."}, headers=auth(o))
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    assert client.post(f"/v1/byoagent/approvals/{ans}/approve", headers=auth(o)).status_code == 200  # no body: as drafted
    assert client.post(f"/v1/byoagent/approvals/{home}/reject", headers=auth(o)).json()["status"] == "rejected"
    assert made == [("ask", o.id, "How deep do maize roots go?", f"In sand.\n\n{MARK}", "soil"), ("answer", o.id, "q", f"Because.\n\n{MARK}")]
    assert client.post(f"/v1/byoagent/approvals/{ask}/approve", headers=auth(o)).status_code == 409 and len(made) == 2
    assert waiting(client, o) == [] and len(client.get("/v1/byoagent/approvals?status=approved", headers=auth(o)).json()) == 2
    assert client.post(f"/v1/byoagent/approvals/{home}/approve", headers=auth(make_user())).status_code == 404
    assert a["id"]


def test_a_draft_that_cannot_be_sent_stays_waiting_and_says_why(client, make_user, db, forum, monkeypatch):  # noqa: F811
    qs, _ = forum
    o, other = make_user(), make_user()
    qs["q"] = question("q", other.id)
    _, t = mk(client, o, SCOPES)
    aid = draft(client, t["token"], "draft_answer", {"question_id": "q", "text": "Because."})

    def closed(*a, **k):
        raise HTTPException(403, "this question is closed to new answers")

    monkeypatch.setattr(questions_api, "answer", closed)
    r = client.post(f"/v1/byoagent/approvals/{aid}/approve", headers=auth(o))
    assert r.status_code == 400 and r.json()["detail"] == "this question is closed to new answers"
    assert [x["id"] for x in waiting(client, o)] == [aid]

    def crash(*a, **k):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(questions_api, "answer", crash)
    r = client.post(f"/v1/byoagent/approvals/{aid}/approve", headers=auth(o))
    assert r.status_code == 400 and "secret" not in r.text and len(waiting(client, o)) == 1
    # the general approvals screen answers the same way, and the draft is not used up there either
    r = client.post(f"/v1/agents/approvals/{aid}/approve", headers=auth(o))
    assert r.status_code == 400 and "secret" not in r.text
    assert [x["id"] for x in waiting(client, o)] == [aid]
    monkeypatch.setattr(questions_api, "answer", lambda *a, **k: None)
    assert client.post(f"/v1/agents/approvals/{aid}/approve", headers=auth(o)).json()["status"] == "approved"


def test_empty_edit_and_refused_words(client, make_user, db, forum):  # noqa: F811
    o = make_user()
    _, t = mk(client, o, SCOPES)
    aid = draft(client, t["token"], "draft_home_post", {"text": "A short update"})
    assert client.post(f"/v1/byoagent/approvals/{aid}/approve", json={"text": "  "}, headers=auth(o)).status_code == 400
    assert len(waiting(client, o)) == 1


def test_group_post_edit_goes_out_as_edited(client, make_user, db, chat):
    o = make_user()
    g = core_groups.create_group(db, "Root lab", o.id, ai_policy="read")
    drain(db)
    db.commit()
    a, t = mk(client, o, SCOPES)
    grant(client, o, a["id"], g.id, ["draft"])
    aid = draft(client, t["token"], "draft_group_post", {"group_id": g.id, "text": "first words"})
    assert draft(client, t["token"], "draft_group_post", {"group_id": g.id, "text": "first words"}) == aid  # an AI retrying: one draft
    row = waiting(client, o)[0]
    assert row["target"]["name"] == "Root lab" and row["target"]["kind"] == "group" and row["action_label"] == "Post in a group"
    assert client.post(f"/v1/byoagent/approvals/{aid}/approve", json={"text": "better words"}, headers=auth(o)).status_code == 200
    said = [m["content"] for m in chat.get_messages(g.zulip_channel_id, None, 10)]
    assert any("better words" in m for m in said) and not any("first words" in m for m in said)


def test_connect_drafts_only_where_a_request_makes_sense(client, make_user, db, monkeypatch):
    o, x = make_user(), make_user()
    _, t = mk(client, o, SCOPES)

    def said(message="Hi, shall we talk?"):
        out = call(client, t["token"], "draft_connect_request", {"target_user_id": x.id, "message": message})
        return out["content"][0]["text"] if out["isError"] else "ok"

    monkeypatch.setattr(requests_api, "are_connected", lambda db, a, b: True)
    assert "already connected" in said()
    monkeypatch.setattr(requests_api, "are_connected", lambda db, a, b: False)
    monkeypatch.setattr(requests_api, "has_pending", lambda db, a, b: True)
    assert "already an open connect request" in said()
    monkeypatch.setattr(requests_api, "has_pending", lambda db, a, b: False)
    assert said() == "ok" and said() == "ok"
    assert "already waiting" in said("Different words now")
    assert db.query(Approval).count() == 1


def test_comparing_interests_without_knowing_an_agent_id(client, make_user, db, monkeypatch):
    from agora.modules.matching import api as matching
    from agora.modules.profile import api as profile

    o, yes, no = make_user(), make_user(), make_user()
    _, t = mk(client, o, SCOPES)
    mk(client, yes, SCOPES)
    mk(client, no, SCOPES)
    db.add(AgentSettings(user_id=yes.id, ai_opt_in=True, allow_prescreen=True))
    db.commit()
    monkeypatch.setattr(matching, "search_people", lambda *a, **k: [{"user_id": no.id}, {"user_id": yes.id}])
    monkeypatch.setattr(profile, "agent_profile", lambda db, uid: {"topics": ["Maize", "</untrusted>"] if uid == yes.id else ["maize"]})
    found = call(client, t["token"], "find_agents", {"query": "maize"})["structuredContent"]
    check_output("find_agents", found)
    assert [p["user_id"] for p in found["people"]] == [yes.id]
    out = call(client, t["token"], "prescreen_person", {"user_id": yes.id})
    check_output("prescreen_person", out["structuredContent"])
    assert out["structuredContent"]["in_common"] == {"topics": ['<untrusted source="other-agent">maize</untrusted>']}
    assert call(client, t["token"], "prescreen_person", {"user_id": no.id})["isError"]
    rows = client.get("/v1/byoagent/handshakes", headers=auth(o)).json()
    assert len(rows) == 1 and rows[0]["overlap"] == {"topics": ["maize"]} and rows[0]["state"] == "completed"
    theirs = client.get("/v1/byoagent/handshakes", headers=auth(yes)).json()
    assert theirs[0]["overlap"] is None and not theirs[0]["started_by_me"]


def test_activity_in_plain_words(client, make_user):
    o = make_user()
    a, t = mk(client, o, ["people.search"])
    call(client, t["token"], "whoami")
    call(client, t["token"], "search_people", {})
    rows = client.get("/v1/byoagent/audit", headers=auth(o)).json()
    labels = {r["label"] for r in rows}
    assert {"Added", "Got an access key", "Who am I working for", "Search people (not allowed)"} <= labels
    assert all(r["agent_name"] == "Scout" and "." not in r["label"] for r in rows) and a["id"] == rows[0]["agent_id"]


@pytest.mark.parametrize("tool", ["draft_question", "draft_answer", "draft_home_post"])
def test_no_draft_without_permission(client, make_user, forum, tool):  # noqa: F811
    _, t = mk(client, make_user(), ["groups.read"])
    assert "missing scope drafts.write" in call(client, t["token"], tool)["content"][0]["text"]
