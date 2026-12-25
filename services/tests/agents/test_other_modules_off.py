"""With `agents` as the only switched-on hidden module, everything here works; what needs another module says so plainly."""
from __future__ import annotations

import pytest

from agora.core import release
from agora.modules.agents import approvals
from agora.modules.agents.models import Approval
from tests.agents.chat_helpers import post
from tests.agents.world import agents_of, group
from tests.conftest import auth


@pytest.fixture(autouse=True)
def _only_agents(monkeypatch):
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "agents")
    release.reload()
    yield
    monkeypatch.undo()
    release.reload()


def test_every_feature_works_alone(client, db, make_user, chat):
    assert not release.is_running("signedskills") and not release.is_running("byoagent") and release.is_running("agents")
    a, b = make_user("Ann"), make_user("Bob")
    g = group(db, a, b, with_assistant=True)
    agents_of(db, a, b)
    post(chat, g.zulip_channel_id, "t", a, "news")
    h = auth(a)
    for path in ("overview", "settings", "usage", "audit", "approvals", "prescreens", "rooms", "rooms/invites", "rooms/candidates",
                 "prescreen/candidates", "personal", "personal/briefs", "personal/draft-groups", f"groups/{g.id}/assistant"):
        r = client.get(f"/v1/agents/{path}", headers=h)
        assert r.status_code == 200, (path, r.text)
    for text in ("summarize", "quiz", "what is new?"):
        assert client.post(f"/v1/agents/groups/{g.id}/ask", json={"text": text}, headers=h).status_code == 200
    assert client.post("/v1/agents/personal/brief", json={}, headers=h).status_code == 200
    d = client.post("/v1/agents/personal/drafts", json={"kind": "post", "group_id": g.id, "instructions": "x"}, headers=h).json()
    assert client.post(f"/v1/agents/approvals/{d['id']}/approve", headers=h).status_code == 200
    d = client.post("/v1/agents/personal/drafts", json={"kind": "intro_note", "target_user_id": b.id}, headers=h).json()
    r = client.post(f"/v1/agents/approvals/{d['id']}/approve", json={"text": "Hello Bob, shall we compare notes?"}, headers=h)
    assert r.status_code == 200, r.text
    req = client.get("/v1/requests/incoming", headers=auth(b)).json()
    assert "compare notes" in str(req)
    assert client.post("/v1/agents/prescreen", json={"other_user_id": b.id}, headers=h).json()["status"] == "done"
    gid = client.post("/v1/agents/rooms", json={"name": "R", "question": "Q", "user_ids": [b.id], "max_rounds": 1}, headers=h).json()["group_id"]
    client.post(f"/v1/agents/rooms/{gid}/accept", headers=auth(b))
    assert client.post(f"/v1/agents/rooms/{gid}/run", json={}, headers=h).json()["status"] == "done"


def test_an_outside_agents_draft_cannot_run_and_says_why(client, db, make_user):
    a = make_user("Ann")
    g = group(db, a)
    row = Approval(owner_id=a.id, agent_id="byo-1", action="post", status="pending", payload={"text": "hi", "group_id": g.id})
    db.add(row)
    db.commit()
    v = approvals.public_view(db, row)
    assert v["fail_reason"] == "This agent is no longer active for you." and v["agent"]["is_external"]
    r = client.post(f"/v1/agents/approvals/{row.id}/approve", headers=auth(a))
    assert r.status_code == 403 and isinstance(r.json()["detail"], str)


def test_spending_needs_an_adult(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    kid = make_user("Kid", age_checked=True, adult_confirmed=False)
    row = Approval(owner_id=kid.id, agent_id="byo-1", action="spend", status="pending", payload={"amount_minor": 100})
    db.add(row)
    db.commit()
    assert client.post(f"/v1/agents/approvals/{row.id}/approve", headers=auth(kid)).status_code == 403
