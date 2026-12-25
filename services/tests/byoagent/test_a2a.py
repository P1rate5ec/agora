from __future__ import annotations

from agora.modules.agents.models import Approval
from tests.conftest import auth


def mk(client, owner, name="A"):
    a = client.post("/v1/byoagent/agents", json={"name": name}, headers=auth(owner)).json()
    t = client.post(f"/v1/byoagent/agents/{a['id']}/tokens", json={"scopes": ["a2a.handshake"]}, headers=auth(owner)).json()
    return a, t["token"]


def send(client, token, target_id, data, method="message/send", task_id=None, rid=1):
    msg = {"role": "user", "parts": [{"data": data}]}
    if task_id:
        msg["taskId"] = task_id
    return client.post(f"/v1/byoagent/a2a/{target_id}", headers={"Authorization": f"Bearer {token}"},
                       json={"jsonrpc": "2.0", "id": rid, "method": method, "params": {"message": msg}}).json()


def test_agent_card_public(client, make_user):
    o = make_user()
    a, _ = mk(client, o)
    card = client.get(f"/v1/byoagent/a2a/{a['id']}/agent-card.json").json()
    assert card["name"] == "A" and card["description"].startswith("AI agent") and a["id"] in card["url"]
    assert card["supportedInterfaces"][0]["protocolBinding"] == "JSONRPC"
    assert o.display_name not in str(card) and o.id not in str(card)
    client.delete(f"/v1/byoagent/agents/{a['id']}", headers=auth(o))
    assert client.get(f"/v1/byoagent/a2a/{a['id']}/agent-card.json").status_code == 404


def test_handshake_bounded_private_and_no_connect(client, make_user, db, monkeypatch):
    o1, o2 = make_user(), make_user()
    _a1, t1 = mk(client, o1, "One")
    a2, _ = mk(client, o2, "Two")
    from agora.modules.agents.models import AgentSettings
    db.add(AgentSettings(user_id=o2.id, ai_opt_in=True, allow_prescreen=True))
    db.commit()
    from agora.modules.profile import api as profile
    monkeypatch.setattr(profile, "agent_profile", lambda db, uid: {"user_id": uid, "topics": ["Genomics", "stats"], "email": "secret@x.org"} if uid == o2.id else {})
    r = send(client, t1, a2["id"], {"topics": ["genomics"], "evil": "x", "goals": "collaborate"}, method="SendMessage")
    task = r["result"]["task"]
    assert task["status"]["state"] == "TASK_STATE_INPUT_REQUIRED"  # it is the caller's move
    theirs = next(h for h in task["history"] if h["role"] == "ROLE_AGENT")["parts"][0]["data"]
    mark = '<untrusted source="other-agent">%s</untrusted>'
    assert theirs == {"topics": [mark % "Genomics", mark % "stats"]} and "secret@x.org" not in str(r)
    mine = next(h for h in task["history"] if h["role"] == "ROLE_USER")["parts"][0]["data"]
    assert mine == {"topics": ["genomics"], "goals": ["collaborate"]}
    r2 = send(client, t1, a2["id"], {"topics": ["stats"]}, method="SendMessage", task_id=task["id"])
    assert r2["result"]["task"]["status"]["state"] == "TASK_STATE_COMPLETED"
    r3 = send(client, t1, a2["id"], {"topics": ["x"]}, task_id=task["id"])
    assert r3["error"]["code"] == -32004  # a finished task takes no more messages (UnsupportedOperation)
    from agora.modules.notifications.models import NotificationItem  # event_log keeps only user_id/kind now
    notes = [{"user_id": n.user_id, "kind": n.kind, "title": n.title, "data": n.data} for n in db.query(NotificationItem)]
    kinds = {(n["user_id"], n["kind"]) for n in notes}
    assert (o1.id, "byoagent.prescreen") in kinds and (o2.id, "byoagent.prescreen") in kinds
    n1 = next(n for n in notes if n["user_id"] == o1.id and n["kind"] == "byoagent.prescreen")
    assert n1["data"]["overlap"]["topics"] and "overlap" not in next(n for n in notes if n["user_id"] == o2.id)["data"]
    assert db.query(Approval).count() == 0  # no connect request, not even a draft
    assert client.get("/v1/byoagent/handshakes", headers=auth(o1)).json()[0]["turns"] == 4


def test_handshake_guards(client, make_user, monkeypatch):
    o1, o2 = make_user(), make_user()
    a1, t1 = mk(client, o1)
    a1b, _ = mk(client, o1, "same owner")
    a2, t2 = mk(client, o2)
    assert send(client, t1, a1b["id"], {})["error"]["code"] == -32001  # same owner
    assert send(client, t1, a1["id"], {})["error"]["code"] == -32001  # itself
    assert send(client, t1, "nope", {})["error"]["code"] == -32001
    from agora.modules.moderation import api as mod
    monkeypatch.setattr(mod, "is_blocked", lambda db, a, b: True)
    assert send(client, t1, a2["id"], {})["error"]["code"] == -32001
    monkeypatch.undo()
    # prescreen switched off by the target owner
    from agora.core import db as core_db
    from agora.modules.agents.models import AgentSettings
    with core_db.session_factory()() as s:
        s.add(AgentSettings(user_id=o2.id, allow_prescreen=False))
        s.commit()
    assert send(client, t1, a2["id"], {})["error"]["code"] == -32001
    # token without scope
    t = client.post(f"/v1/byoagent/agents/{a1['id']}/tokens", json={"scopes": ["groups.read"]}, headers=auth(o1)).json()["token"]
    assert send(client, t, a2["id"], {})["error"]["code"] == -32000
    assert client.post(f"/v1/byoagent/a2a/{a2['id']}", json={}).status_code == 401
    # a third agent cannot read someone else's task
    r = client.post(f"/v1/byoagent/a2a/{a2['id']}", headers={"Authorization": f"Bearer {t2}"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tasks/get", "params": {"id": "missing"}}).json()
    assert r["error"]["code"] == -32001


def test_prescreen_fails_closed_without_explicit_opt_in(client, make_user, db):
    from agora.modules.agents.models import AgentSettings
    from agora.modules.byoagent.models import A2ATask

    o1, o2 = make_user(), make_user()
    _a1, t1 = mk(client, o1)
    a2, _ = mk(client, o2)
    assert send(client, t1, a2["id"], {"topics": ["x"]})["error"]["code"] == -32001  # no settings row at all
    row = AgentSettings(user_id=o2.id)  # a default row (e.g. created by visiting settings) is not an opt-in
    db.add(row)
    db.commit()
    assert send(client, t1, a2["id"], {"topics": ["x"]})["error"]["code"] == -32001
    assert db.query(A2ATask).count() == 0
    row.ai_opt_in = True
    db.commit()
    assert "result" in send(client, t1, a2["id"], {"topics": ["x"]})


def _pair(client, make_user, db):
    from agora.modules.agents.models import AgentSettings

    o1, o2 = make_user(), make_user()
    a1, t1 = mk(client, o1, "One")
    a2, t2 = mk(client, o2, "Two")
    db.add(AgentSettings(user_id=o2.id, ai_opt_in=True, allow_prescreen=True))
    db.commit()
    return a1, t1, a2, t2


def _rpc(client, token, target, method, params, **headers):
    return client.post(f"/v1/byoagent/a2a/{target}", headers={"Authorization": f"Bearer {token}", **headers},
                       json={"jsonrpc": "2.0", "id": 7, "method": method, "params": params}).json()


def test_v1_shapes_have_every_required_field(client, make_user, db):
    _, t1, a2, t2 = _pair(client, make_user, db)
    msg = {"messageId": "m-1", "role": "ROLE_USER", "parts": [{"data": {"topics": ["x"]}, "mediaType": "application/json"}]}
    task = _rpc(client, t1, a2["id"], "SendMessage", {"message": msg}, **{"A2A-Version": "1.0"})["result"]["task"]
    assert task["id"] and task["contextId"] and task["status"]["timestamp"].endswith("Z") and "kind" not in task
    assert [h["role"] for h in task["history"]] == ["ROLE_USER", "ROLE_AGENT"] and task["history"][0]["messageId"] == "m-1"
    assert all(h["messageId"] and h["taskId"] == task["id"] and h["contextId"] == task["contextId"] for h in task["history"])
    done = _rpc(client, t1, a2["id"], "SendMessage", {"message": {**msg, "messageId": "m-2", "taskId": task["id"], "contextId": task["contextId"],
                                                                  "metadata": {"final": True}}})["result"]["task"]
    assert done["status"]["state"] == "TASK_STATE_COMPLETED" and done["artifacts"][0]["artifactId"] and done["artifacts"][0]["parts"]
    got = _rpc(client, t1, a2["id"], "GetTask", {"id": task["id"], "historyLength": 1}, **{"A2A-Version": "1.0.3"})["result"]
    assert got["id"] == task["id"] and len(got["history"]) == 1  # the task itself, no wrapper
    seen = _rpc(client, t2, a2["id"], "GetTask", {"id": task["id"]})["result"]  # for the other side, OUR words are the untrusted ones
    assert seen["history"][0]["parts"][0]["data"]["topics"] == ['<untrusted source="other-agent">x</untrusted>']


def test_v03_shapes(client, make_user, db):
    _, t1, a2, _ = _pair(client, make_user, db)
    msg = {"kind": "message", "messageId": "m", "role": "user", "parts": [{"kind": "data", "data": {"topics": ["x"]}}]}
    task = _rpc(client, t1, a2["id"], "message/send", {"message": msg})["result"]
    assert task["kind"] == "task" and task["status"]["state"] == "input-required"
    assert [(h["kind"], h["role"], h["parts"][0]["kind"]) for h in task["history"]] == [("message", "user", "data"), ("message", "agent", "data")]
    assert _rpc(client, t1, a2["id"], "tasks/get", {"id": task["id"]})["result"]["id"] == task["id"]
    assert _rpc(client, t1, a2["id"], "tasks/cancel", {"id": task["id"]})["result"]["status"]["state"] == "canceled"
    assert _rpc(client, t1, a2["id"], "tasks/cancel", {"id": task["id"]})["error"]["code"] == -32002


def test_versions_and_errors(client, make_user, db):
    _, t1, a2, t2 = _pair(client, make_user, db)
    good = {"message": {"messageId": "m", "role": "ROLE_USER", "parts": [{"data": {"topics": ["x"]}}]}}
    err = _rpc(client, t1, a2["id"], "SendMessage", good, **{"A2A-Version": "2.0"})["error"]
    assert err["code"] == -32009 and err["data"][0]["reason"] == "VERSION_NOT_SUPPORTED" and err["data"][0]["domain"] == "a2a-protocol.org"
    assert _rpc(client, t1, a2["id"], "message/send", good, **{"A2A-Version": "1.0"})["error"]["code"] == -32601
    text_only = {"message": {"messageId": "m", "role": "ROLE_USER", "parts": [{"text": "hello"}]}}
    assert _rpc(client, t1, a2["id"], "SendMessage", text_only)["error"]["code"] == -32005
    own_ctx = {"message": {**good["message"], "contextId": "mine"}}
    assert _rpc(client, t1, a2["id"], "SendMessage", own_ctx)["error"]["code"] == -32602
    task = _rpc(client, t1, a2["id"], "SendMessage", good)["result"]["task"]
    other = {"message": {**good["message"], "taskId": task["id"], "contextId": "ctx-other"}}
    assert _rpc(client, t1, a2["id"], "SendMessage", other)["error"]["code"] == -32602
    assert _rpc(client, t2, a2["id"], "CancelTask", {"id": task["id"]})["error"]["code"] == -32001  # only the starter may cancel


def test_cards_for_both_versions_say_nothing_the_member_wrote_about_themselves(client, make_user):
    o = make_user()
    a = client.post("/v1/byoagent/agents", json={"name": "Scout", "description": "works for a private lab"}, headers=auth(o)).json()
    path = f"/v1/byoagent/a2a/{a['id']}/agent-card.json"
    v1, v03 = client.get(path).json(), client.get(path, headers={"A2A-Version": "0.3"}).json()
    assert "private lab" not in str(v1) + str(v03)
    assert v1["securitySchemes"]["bearer"]["httpAuthSecurityScheme"]["scheme"] == "Bearer" and v1["securityRequirements"]
    assert v03["securitySchemes"]["bearer"] == {"type": "http", "scheme": "bearer"} and "supportedInterfaces" not in v03


def test_handshakes_list_is_mine_named_and_not_cut_by_other_members(client, make_user, db, monkeypatch):
    from agora.modules.byoagent import a2a
    from agora.modules.byoagent.models import A2ATask

    a1, t1, a2, _ = _pair(client, make_user, db)
    good = {"message": {"messageId": "m", "role": "ROLE_USER", "parts": [{"data": {"topics": ["x"]}}], "metadata": {"final": True}}}
    _rpc(client, t1, a2["id"], "SendMessage", good)
    for i in range(5):
        db.add(A2ATask(initiator_agent_id=f"p{i}", target_agent_id=f"q{i}", turns=[], max_turns=4))
    db.commit()
    rows = a2a.handshakes(db, api_owner(db, a1["id"]), limit=1)
    assert len(rows) == 1 and rows[0]["my_agent_name"] == "One" and rows[0]["started_by_me"] and rows[0]["state"] == "completed"
    assert a2["id"] not in str(rows)


def api_owner(db, agent_id):
    from agora.modules.byoagent.models import ByoAgent

    return db.get(ByoAgent, agent_id).owner_id
