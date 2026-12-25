"""Opt-out, account deletion, export, retention, and the agent's chat account."""
from __future__ import annotations

from datetime import timedelta

from agora.core import events
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.sideeffects import drain
from agora.modules.agents import api as agents_api
from agora.modules.agents import identity
from agora.modules.agents import runtime as rt
from agora.modules.agents.models import (
    Agent,
    AgentMemory,
    Approval,
    AuditLog,
    Brief,
    BudgetCounter,
    Prescreen,
    RateHit,
    Room,
    RoomSeat,
    Usage,
)
from tests.agents.chat_helpers import post
from tests.agents.world import agents_of, group
from tests.conftest import auth


def _busy_life(client, db, make_user, chat, fake_llm):
    a, b = make_user("Ann"), make_user("Bob")
    g = group(db, a, b, with_assistant=True)
    agents_of(db, a, b)
    post(chat, g.zulip_channel_id, "t", a, "news")
    client.post(f"/v1/agents/groups/{g.id}/ask", json={"text": "ANN-QUESTION"}, headers=auth(a))
    client.post(f"/v1/agents/groups/{g.id}/ask", json={"text": "BOB-QUESTION"}, headers=auth(b))
    client.post("/v1/agents/personal/brief", json={}, headers=auth(a))
    client.post("/v1/agents/personal/drafts", json={"kind": "post", "group_id": g.id, "instructions": "x"}, headers=auth(a))
    client.post("/v1/agents/prescreen", json={"other_user_id": b.id}, headers=auth(a))
    gid = client.post("/v1/agents/rooms", json={"name": "R", "question": "Q", "user_ids": [a.id], "max_rounds": 2}, headers=auth(b)).json()["group_id"]
    client.post(f"/v1/agents/rooms/{gid}/accept", headers=auth(a))
    client.post(f"/v1/agents/rooms/{gid}/run", json={}, headers=auth(b))
    own = client.post("/v1/agents/rooms", json={"name": "Mine", "question": "ANN-ROOM", "user_ids": [b.id]}, headers=auth(a)).json()["group_id"]
    db.expire_all()
    return a, b, g, gid, own


def test_export_has_my_side_only(client, db, make_user, chat, fake_llm):
    a, b, _g, gid, own = _busy_life(client, db, make_user, chat, fake_llm)
    mine, theirs = agents_api.export_user_data(db, a.id), agents_api.export_user_data(db, b.id)
    assert "ANN-QUESTION" in str(mine["memory"]) and "BOB-QUESTION" not in str(mine) and "ANN-QUESTION" not in str(theirs)
    assert len(mine["briefs"]) == 1 and len(mine["prescreens"]) == 1 and len(mine["approvals"]) == 1
    rooms = {r["group_id"]: r for r in mine["rooms"]}
    assert rooms[gid]["my_seat"] == "joined" and len(rooms[gid]["my_agent_said"]) == 1 and rooms[own]["created_by_me"]
    assert "ANN-ROOM" not in str(theirs)  # only invited so far


def test_deletion_leaves_nothing_of_the_person(client, db, make_user, chat, fake_llm):
    a, _b, _g, gid, own = _busy_life(client, db, make_user, chat, fake_llm)
    a_agent = db.query(Agent).filter_by(owner_user_id=a.id).one()
    events.publish(db, "user.deleted", {"user_id": a.id})
    db.commit()
    db.expire_all()
    for model, col in ((Approval, Approval.owner_id), (Brief, Brief.owner_id), (RoomSeat, RoomSeat.owner_id), (Room, Room.created_by),
                       (Usage, Usage.owner_id), (AuditLog, AuditLog.owner_id), (AuditLog, AuditLog.actor_id), (BudgetCounter, BudgetCounter.scope_id)):
        assert db.query(model).filter(col == a.id).count() == 0, model
    assert db.query(Prescreen).count() == 0 and db.query(Room).filter_by(group_id=own).count() == 0
    assert "ANN-QUESTION" not in str([m.recent for m in db.query(AgentMemory)]) and "BOB-QUESTION" in str([m.recent for m in db.query(AgentMemory)])
    assert a_agent.id not in str(db.query(Room).filter_by(group_id=gid).one().turns)
    assert db.query(RateHit).filter(RateHit.key.contains(a_agent.id)).count() == 0
    assert rt.usage_totals(db, "system", "system")["day"]["tokens"] == 0  # not charged to somebody else
    assert db.get(User, a_agent.user_id).status == "deleted" and a_agent.api_key_enc == ""


def test_opting_out_cancels_and_forgets(client, db, make_user, chat, fake_llm):
    a, _b, _g, _gid, _own = _busy_life(client, db, make_user, chat, fake_llm)
    client.put("/v1/agents/settings", json={"ai_opt_in": False}, headers=auth(a))
    db.expire_all()
    assert client.get("/v1/agents/approvals", headers=auth(a)).json() == []
    assert "ANN-QUESTION" not in str([m.recent for m in db.query(AgentMemory)])
    assert {s.status for s in db.query(RoomSeat).filter_by(owner_id=a.id)} == {"left"}
    assert len(client.get("/v1/agents/personal/briefs", headers=auth(a)).json()) == 1  # their own; they can delete it


def test_retention(client, db, make_user, chat, fake_llm):
    a, _b, _g, _gid, _own = _busy_life(client, db, make_user, chat, fake_llm)
    assert ("agents.purge_expired", 86400) in [(n, i) for n, _f, i in agents_api.PERIODIC_JOBS]
    agents_api.purge_expired(db)
    assert db.query(Brief).count() == 1 and db.query(Approval).filter_by(status="pending").count() == 1
    out = agents_api.purge_expired(db, now=utcnow() + timedelta(days=8))
    assert out["approvals_expired"] == 1 and db.query(RateHit).count() == 0
    db.commit()
    client.post(f"/v1/agents/approvals/{db.query(Approval).one().id}/approve", headers=auth(a))
    db.add(Approval(owner_id=a.id, action="post", status="approved", decided_at=utcnow(), payload={"text": "T", "group_id": "g"}))
    db.flush()
    agents_api.purge_expired(db, now=utcnow() + timedelta(days=200))
    assert db.query(Brief).count() == db.query(Prescreen).count() == db.query(AgentMemory).count() == 0
    (kept,) = db.query(Approval).all()
    assert kept.payload == {"group_id": "g"} and db.query(Usage).count() > 0


def test_agent_exists_when_the_chat_engine_is_down_and_joins_later(client, db, make_user, chat, monkeypatch):
    a = make_user("Ann")
    g = group(db, a)
    real = chat.create_bot
    monkeypatch.setattr(chat, "create_bot", lambda *x: 1 / 0)
    st = client.post(f"/v1/agents/groups/{g.id}/assistant", json={"enabled": True}, headers=auth(a))
    assert st.status_code == 200 and st.json()["working"]
    r = client.post(f"/v1/agents/groups/{g.id}/ask", json={"text": "hi", "post": True}, headers=auth(a)).json()
    assert r["delivered"] == "posted"  # goes out under Agora's own account with the agent's name in the text
    monkeypatch.setattr(chat, "create_bot", real)
    chat.calls.clear()
    drain(db)
    db.commit()
    db.expire_all()
    user = db.get(User, st.json()["agent_user_id"])
    agent = db.query(Agent).filter_by(user_id=user.id).one()
    assert user.zulip_user_id and agent.bot_email
    assert any(c[0][1] == [user.zulip_user_id] for c in chat.called("add_channel_members"))


def test_the_chat_key_is_sealed_and_registered_before_speaking(client, db, make_user, chat, monkeypatch):
    a = make_user("Ann")
    g = group(db, a, with_assistant=True)
    agent = db.query(Agent).filter_by(group_id=g.id).one()
    assert agent.api_key_enc.startswith("enc:v1:")
    keys = []
    monkeypatch.setattr(chat, "register_bot_key", lambda *x: keys.append(x), raising=False)
    client.post(f"/v1/agents/groups/{g.id}/ask", json={"text": "hi", "post": True}, headers=auth(a))
    assert keys and keys[0][1] == agent.bot_email and keys[0][2] and "enc:" not in keys[0][2]
    agent.api_key_enc = "enc:v1:broken"
    assert identity.speak_as(db, agent) == agent.bot_email  # still speaks, named by the bridge
