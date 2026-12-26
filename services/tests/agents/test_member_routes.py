"""Overview, assistant state, briefs, drafts, suggestions, names in the audit trail, settings."""
from __future__ import annotations

import time
from datetime import timedelta

from agora.core import groups
from agora.core.ids import utcnow
from agora.modules.agents import api as agents_api
from agora.modules.agents.models import GroupAiWindow
from agora.modules.notifications.models import NotificationItem
from tests.agents.chat_helpers import post
from tests.agents.world import agents_of, group, opt_in, prompts, share_profile
from tests.conftest import auth


def test_overview(client, db, make_user):
    a, b = make_user("Ann"), make_user("Bob")
    out = client.get("/v1/agents/overview", headers=auth(a)).json()
    assert out["ai_opt_in"] is False and out["personal_agent"] is None and out["pending_approvals"] == 0 and out["room_invites"] == 0
    g = group(db, a, b)
    agents_of(db, a, b)
    client.post("/v1/agents/personal/drafts", json={"kind": "post", "group_id": g.id, "instructions": "x"}, headers=auth(a))
    client.post("/v1/agents/rooms", json={"name": "R", "question": "Q", "user_ids": [a.id]}, headers=auth(b))
    out = client.get("/v1/agents/overview", headers=auth(a)).json()
    assert out["personal_agent"]["name"] == "Ann agent" and out["pending_approvals"] == 1 and out["room_invites"] == 1
    assert out["usage"]["today_requests"] == 1


def test_assistant_state(client, db, make_user):
    a, b, eve = make_user("Ann"), make_user("Bob"), make_user("Eve")
    g = group(db, a, b, policy="read")
    url = f"/v1/agents/groups/{g.id}/assistant"
    st = client.get(url, headers=auth(b)).json()
    assert not st["enabled"] and not st["working"] and "off" in st["reason"] and st["can_manage"] is False and st["usage"] is None
    assert client.get(url, headers=auth(eve)).status_code == 403
    client.post(url, json={"enabled": True}, headers=auth(a))
    st = client.get(url, headers=auth(a)).json()
    assert st["working"] and st["reason"] is None and st["replies"] == "private" and st["ai_since"] and st["usage"]["text"].startswith("This group")
    assert [c["command"] for c in st["commands"]][:2] == ["summarize", "papers"]
    client.put(f"/v1/groups/{g.id}/ai-policy", json={"ai_policy": "humans_only"}, headers=auth(a))
    st = client.get(url, headers=auth(b)).json()
    assert not st["working"] and "humans-only" in st["reason"] and st["ai_since"] is None and st["replies"] == "none"
    # turning it off and on again keeps one assistant
    client.put(f"/v1/groups/{g.id}/ai-policy", json={"ai_policy": "post", "confirm_post": True}, headers=auth(a))
    first = client.post(url, json={"enabled": False}, headers=auth(a)).json()
    again = client.post(url, json={"enabled": True}, headers=auth(a)).json()
    assert first["agent_user_id"] == again["agent_user_id"] and again["working"] and again["replies"] == "topic"
    groups.remove_member(db, g.id, again["agent_user_id"])  # an admin removed it like any member
    db.commit()
    st = client.get(url, headers=auth(a)).json()
    assert not st["working"] and "removed" in st["reason"]
    assert client.post(f"/v1/agents/groups/{g.id}/ask", json={"text": "hi"}, headers=auth(a)).status_code == 404


def test_brief_is_kept_and_only_mine(client, db, make_user, chat, fake_llm):
    a, b = make_user("Ann"), make_user("Bob")
    g = group(db, a, b)
    agents_of(db, a, b)
    empty = client.post("/v1/agents/personal/brief", json={}, headers=auth(a)).json()
    assert empty["id"] is None and "Nothing new" in empty["brief"] and fake_llm.calls == []
    db.query(GroupAiWindow).filter_by(group_id=g.id).one().ai_since = utcnow() - timedelta(days=60)
    db.commit()
    post(chat, g.zulip_channel_id, "t", b, "three weeks old", ts=time.time() - 21 * 86400)
    post(chat, g.zulip_channel_id, "t", b, "two days old", ts=time.time() - 2 * 86400)
    post(chat, g.zulip_channel_id, "t", b, "today")
    fake_llm.responses += ["Daily text", "Weekly text"]
    daily = client.post("/v1/agents/personal/brief", json={"period": "daily"}, headers=auth(a)).json()
    assert daily["brief"] == "Daily text" and "today" in prompts(fake_llm) and "two days old" not in prompts(fake_llm)
    client.post("/v1/agents/personal/brief", json={"period": "weekly"}, headers=auth(a))
    assert "two days old" in prompts(fake_llm) and "three weeks old" not in prompts(fake_llm)
    rows = client.get("/v1/agents/personal/briefs", headers=auth(a)).json()
    assert [r["preview"] for r in rows] == ["Weekly text", "Daily text"] and rows[0]["groups"] == 1
    note = db.query(NotificationItem).filter_by(kind="agents.brief", user_id=a.id).first()
    url = f"/v1/agents/personal/briefs/{daily['id']}"
    assert note.data["brief_id"] and client.get(url, headers=auth(a)).json()["brief"] == "Daily text"
    assert client.get(url, headers=auth(b)).status_code == 404 and client.delete(url, headers=auth(b)).status_code == 404
    assert client.delete(url, headers=auth(a)).status_code == 204 and client.get(url, headers=auth(a)).status_code == 404


def test_one_unreadable_group_does_not_cost_the_others(client, db, make_user, chat, fake_llm, monkeypatch):
    a = make_user("Ann")
    bad, good = group(db, a, name="Bad"), group(db, a, name="Good")
    agents_of(db, a)
    post(chat, good.zulip_channel_id, "t", a, "readable")
    real = chat.get_messages

    def flaky(channel_id, **k):
        if channel_id == bad.zulip_channel_id:
            raise RuntimeError("down")
        return real(channel_id, **k)

    monkeypatch.setattr(chat, "get_messages", flaky)
    assert client.post("/v1/agents/personal/brief", json={}, headers=auth(a)).json()["groups"] == 1


def test_drafts_only_where_they_can_be_sent(client, db, make_user):
    a, b = make_user("Ann"), make_user("Bob")
    ok, humans = group(db, a, name="Open"), group(db, a, policy="humans_only", name="Humans")
    agents_of(db, a)
    assert client.get("/v1/agents/personal/draft-groups", headers=auth(a)).json() == [{"id": ok.id, "name": "Open"}]
    d = "/v1/agents/personal/drafts"
    r = client.post(d, json={"kind": "post", "group_id": humans.id}, headers=auth(a))
    assert r.status_code == 403 and "humans-only" in r.json()["detail"]
    assert client.post(d, json={"kind": "post"}, headers=auth(a)).json()["detail"] == "choose a group for the post"
    assert client.post(d, json={"kind": "intro_note"}, headers=auth(a)).json()["detail"] == "choose a person for the note"
    client.post(f"/v1/moderation/blocks/{a.id}", headers=auth(b))
    assert client.post(d, json={"kind": "intro_note", "target_user_id": b.id}, headers=auth(a)).status_code == 403
    r = client.post(d, json={"kind": "post", "group_id": ok.id, "instructions": "x"}, headers=auth(a)).json()
    r = client.post(f"/v1/agents/approvals/{r['id']}/approve", json={"text": "  "}, headers=auth(a))
    assert r.status_code == 400 and "empty" in r.json()["detail"]


def test_suggestions_have_names(client, db, make_user, monkeypatch):
    from agora.modules.matching import api as matching_api

    a, b = make_user("Ann"), make_user("Bob")
    agents_of(db, a)
    r = client.get("/v1/agents/personal/suggestions", headers=auth(a))
    assert r.status_code == 400 and "profile page" in r.json()["detail"]
    share_profile(monkeypatch, {a.id: {"topics": ["CRISPR"]}})
    asked = []
    monkeypatch.setattr(matching_api, "search_people", lambda db, text, **k: asked.append(text) or [
        {"user_id": b.id, "score": 0.9, "why": "Works with CRISPR"}, {"user_id": "gone", "score": 0.8, "why": ""}])
    assert client.get("/v1/agents/personal/suggestions", headers=auth(a)).json() == [
        {"user_id": b.id, "name": "Bob", "why": "Works with CRISPR", "score": 0.9}]
    assert asked == ["CRISPR"]


def test_personal_agent_rename_and_remove(client, db, make_user, chat):
    a = make_user("Ann")
    g = group(db, a)
    agents_of(db, a)
    r = client.patch("/v1/agents/personal", json={"name": "Scout"}, headers=auth(a))
    assert r.json()["name"] == "Scout"
    assert client.patch("/v1/agents/personal", json={"name": "  "}, headers=auth(a)).status_code == 400
    client.post("/v1/agents/personal/drafts", json={"kind": "post", "group_id": g.id, "instructions": "x"}, headers=auth(a))
    assert client.delete("/v1/agents/personal", headers=auth(a)).status_code == 204
    assert client.get("/v1/agents/personal", headers=auth(a)).status_code == 404 and chat.called("deactivate_user")
    assert client.get("/v1/agents/approvals", headers=auth(a)).json() == []
    assert client.post("/v1/agents/personal", json={}, headers=auth(a)).status_code == 200


def test_settings_show_what_is_shared_and_refuse_unknown_features(client, db, make_user, monkeypatch):
    a = make_user("Ann")
    share_profile(monkeypatch, {a.id: {"topics": ["X"], "bio": ""}})
    out = client.put("/v1/agents/settings", json={"tiers": {"personal.brief": "deep"}}, headers=auth(a)).json()
    assert out["shared_fields"] == ["topics"]
    assert {"key": "personal.brief", "label": "Catch-up briefs", "tier": "deep"} in out["tier_choices"]
    assert client.put("/v1/agents/settings", json={"tiers": {"nope": "deep"}}, headers=auth(a)).status_code == 400


def test_audit_trail_in_plain_words(client, db, make_user):
    a = make_user("Ann")
    g = group(db, a, with_assistant=True)
    client.post(f"/v1/agents/groups/{g.id}/ask", json={"text": "hi", "post": True}, headers=auth(a))
    rows = client.get("/v1/agents/audit", headers=auth(a)).json()
    assert {r["action_label"] for r in rows} >= {"Group assistant turned on", "Group assistant replied in the group"}
    assert all(r["group_name"] == "Bio group" for r in rows if r["group_id"]) and rows[0]["agent_name"] == "Group Assistant"
    (s,) = agents_api.audit_summary(db, g.id)
    assert s["agent_name"] == "Group Assistant" and s["count"] >= 2 and s["first_at"] <= s["last_at"]


def test_ask_post_shares_the_way_the_group_allows(client, db, make_user, chat, monkeypatch):
    a = make_user("Ann")
    g = group(db, a, with_assistant=True)
    url, body = f"/v1/agents/groups/{g.id}/ask", {"text": "hi", "post": True}
    assert client.post(url, json=body, headers=auth(a)).json()["delivered"] == "posted"
    real = chat.send_channel_message
    monkeypatch.setattr(chat, "send_channel_message", lambda *x, **k: 1 / 0)
    assert client.post(url, json=body, headers=auth(a)).json()["delivered"] == "queued"
    monkeypatch.setattr(chat, "send_channel_message", real)
    from agora.core.sideeffects import SideEffect, drain

    n = len(chat.called("send_channel_message"))
    drain(db)
    db.commit()
    assert len(chat.called("send_channel_message")) == n + 1
    assert db.query(SideEffect).filter_by(kind="agents.deliver").one().payload == {}  # the text is not kept
    client.put(f"/v1/groups/{g.id}/ai-policy", json={"ai_policy": "read"}, headers=auth(a))
    assert client.post(url, json=body, headers=auth(a)).json()["delivered"] == "dm"
    opt_in(db, a)
    assert groups.is_member(db, g.id, a.id)
