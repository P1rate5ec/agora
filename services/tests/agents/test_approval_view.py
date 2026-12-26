"""The approval view members decide on: names instead of ids, the full draft, live reasons, no raw payload."""
from __future__ import annotations

from datetime import timedelta

from agora.core import groups
from agora.core.ids import utcnow
from agora.core.sideeffects import drain
from agora.modules.agents import approvals, personal
from agora.modules.agents import runtime as rt
from agora.modules.agents.models import Approval
from tests.conftest import auth

KEYS = {"id", "action", "action_label", "status", "text", "editable", "target", "agent", "created_at", "expires_at",
        "fail_reason"}


def _world(db, make_user, text="Hello team"):
    ann, bob = make_user("Ann"), make_user("Bob")
    g = groups.create_group(db, "Protein folding", ann.id, ai_policy="post")
    drain(db)
    rt.get_settings_row(db, ann.id).ai_opt_in = True
    agent = personal.create_personal(db, ann.id, "Helper")
    a = personal._create_approval(db, agent, "post", {"text": text, "group_id": g.id, "topic": "methods"})
    db.commit()
    return ann, bob, g, agent, a


def test_post_view_by_name(client, db, make_user):
    ann, _bob, g, _agent, a = _world(db, make_user, "x" * 3000)
    (v,) = client.get("/v1/agents/approvals", headers=auth(ann)).json()
    assert set(v) == KEYS and v["id"] == a.id
    assert v["action_label"] == "Post in a group" and v["text"] == "x" * 3000 and v["editable"] is True
    assert v["target"] == {"kind": "group", "id": g.id, "name": "Protein folding", "topic": "methods"}
    assert v["agent"] == {"name": "Helper", "is_external": False} and v["fail_reason"] is None and v["expires_at"]


def test_person_target_by_name_and_hidden_when_blocked(client, db, make_user):
    ann, bob, _g, agent, _a = _world(db, make_user)
    row = personal._create_approval(db, agent, "intro_note", {"text": "Hi", "target_user_id": bob.id})
    db.commit()
    assert approvals.public_view(db, row)["target"] == {"kind": "person", "id": bob.id, "name": "Bob", "topic": None}
    assert client.post(f"/v1/moderation/blocks/{ann.id}", headers=auth(bob)).status_code == 201
    db.expire_all()
    v = approvals.public_view(db, row)
    assert v["target"]["name"] == "A member who is not available" and v["fail_reason"]


def test_expired_leaves_the_queue_and_says_so(client, db, make_user):
    ann, _bob, _g, _agent, a = _world(db, make_user)
    a.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert client.get("/v1/agents/approvals", headers=auth(ann)).json() == []
    (v,) = client.get("/v1/agents/approvals?status=expired", headers=auth(ann)).json()
    assert v["status"] == "expired" and v["editable"] is False and "in time" in v["fail_reason"]
    assert client.get("/v1/agents/approvals?status=nope", headers=auth(ann)).status_code == 422


def test_reason_is_live_when_the_group_changed(db, make_user):
    ann, _bob, g, _agent, a = _world(db, make_user)
    groups.add_member(db, g.id, make_user("Cat").id)
    groups.remove_member(db, g.id, ann.id)
    v = approvals.public_view(db, a)
    assert v["fail_reason"] == "You are no longer a member of that group." and v["target"]["name"] != "Protein folding"


def test_outside_agent_and_spend_are_plain(db, make_user):
    ann = make_user("Ann")
    row = Approval(owner_id=ann.id, agent_id="byo-1", action="spend", status="pending",
                   payload={"amount_minor": 1250, "purpose": "compute", "reason": "GPU hours"})
    db.add(row)
    db.flush()
    v = approvals.public_view(db, row)
    assert v["agent"]["is_external"] is True and v["text"] == "Pay 12.50: GPU hours" and v["editable"] is False
    assert v["action_label"] == "Spend money"


def test_edited_text_is_what_is_sent(client, db, make_user, chat):
    ann, _bob, _g, _agent, a = _world(db, make_user)
    r = client.post(f"/v1/agents/approvals/{a.id}/approve", json={"text": "Edited"}, headers=auth(ann))
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["text"] == "Edited"
    assert "Edited" in chat.called("send_as_user")[-1][0][2]
