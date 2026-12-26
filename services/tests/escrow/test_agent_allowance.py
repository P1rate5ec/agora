"""W3-DEF-1: an agent principal is known to escrow by its User id; passport's allowance is keyed by the agent id."""
from __future__ import annotations

from agora.modules.escrow import agentspend
from tests.conftest import auth

MS = [{"amount_minor": 800}]


def _world(client, make_user, purposes=("escrow:dataset:USD",)):
    owner, peer = make_user("Owner"), make_user("Peer")
    agent = client.post("/v1/byoagent/agents", json={"name": "Scout"}, headers=auth(owner)).json()
    r = client.put(f"/v1/passport/agents/{agent['id']}/allowance", headers=auth(owner),
                   json={"per_tx_minor": 1000, "per_day_minor": 1500, "per_month_minor": 5000,
                         "purposes": list(purposes), "counterparties": None, "currency": "USD"})
    assert r.status_code == 200, r.text
    return owner, peer, agent


def _spend_approvals(client, user):
    return [a for a in client.get("/v1/byoagent/approvals", headers=auth(user)).json() if a["action"] == "spend"]


def test_user_id_maps_to_passport_agent_id(client, make_user, db):
    owner, _peer, agent = _world(client, make_user)
    assert agent["id"] != agent["user_id"]
    assert agentspend._passport_agent_id(db, agent["user_id"]) == agent["id"]
    # humans and unknown ids are never mapped to somebody's agent: passport then refuses them
    assert agentspend._passport_agent_id(db, owner.id) == owner.id
    assert agentspend._passport_agent_id(db, "nope") == "nope"


def test_agent_inside_allowance_creates_draft_and_reserves(client, make_user):
    owner, peer, agent = _world(client, make_user)
    bot = auth(agent["user_id"])
    body = {"seller_id": peer.id, "title": "t", "purpose": "dataset", "milestones": MS}
    r = client.post("/v1/escrow/deals", json=body, headers=bot)
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "draft"
    al = client.get(f"/v1/passport/agents/{agent['id']}/allowance", headers=auth(owner)).json()
    assert al["spent_today_minor"] == 800
    assert _spend_approvals(client, owner) == []


def test_agent_outside_allowance_is_refused_and_owner_sees_approval(client, make_user):
    owner, peer, agent = _world(client, make_user)
    bot = auth(agent["user_id"])
    body = {"seller_id": peer.id, "title": "t", "purpose": "dataset", "milestones": [{"amount_minor": 1001}]}
    r = client.post("/v1/escrow/deals", json=body, headers=bot)
    assert r.status_code == 403, r.text
    assert r.json()["needs_human"] is True
    pending = _spend_approvals(client, owner)
    assert len(pending) == 1 and pending[0]["id"] == r.json()["approval_id"]
    assert pending[0]["payload"]["amount_minor"] == 1001
    # no deal was created and nothing was reserved
    assert client.get("/v1/escrow/deals", headers=bot).json() == []
    al = client.get(f"/v1/passport/agents/{agent['id']}/allowance", headers=auth(owner)).json()
    assert al["spent_today_minor"] == 0
    assert _spend_approvals(client, peer) == []


def test_agent_without_allowance_or_revoked_is_refused(client, make_user):
    _owner, peer, agent = _world(client, make_user, purposes=())
    bot = auth(agent["user_id"])
    body = {"seller_id": peer.id, "title": "t", "purpose": "dataset", "milestones": MS}
    assert client.post("/v1/escrow/deals", json=body, headers=bot).status_code == 403
    other = make_user("Loose bot", is_agent=True)  # an agent user with no owner and no passport
    assert client.post("/v1/escrow/deals", json=body, headers=auth(other)).status_code == 403


def test_builtin_personal_agent_maps_and_can_draft_inside_its_allowance(client, make_user, db):
    """W3-DEF-1, open part: built-in agents were always refused (no lookup from the agent's User id)."""
    from agora.modules.agents import runtime

    owner, peer = make_user("Owner2"), make_user("Peer2")
    agent = runtime.create_agent(db, "personal", "Helper", owner_user_id=owner.id)
    db.commit()
    assert agentspend._passport_agent_id(db, agent.user_id) == agent.id
    body = {"seller_id": peer.id, "title": "t", "purpose": "dataset", "milestones": MS}
    bot = auth(agent.user_id)
    # no allowance yet: refused, and the owner (nobody else) gets the approval request
    r = client.post("/v1/escrow/deals", json=body, headers=bot)
    assert r.status_code == 403 and r.json().get("needs_human") is True
    r = client.put(f"/v1/passport/agents/{agent.id}/allowance", headers=auth(owner),
                   json={"per_tx_minor": 1000, "per_day_minor": 1500, "per_month_minor": 5000,
                         "purposes": ["escrow:dataset:USD"], "counterparties": None, "currency": "USD"})
    assert r.status_code == 200, r.text
    r = client.post("/v1/escrow/deals", json=body, headers=bot)
    assert r.status_code == 200 and r.json()["state"] == "draft", r.text
    # over the per-transaction limit: refused again
    big = {**body, "milestones": [{"amount_minor": 1001}]}
    assert client.post("/v1/escrow/deals", json=big, headers=bot).status_code == 403


def test_system_agent_without_owner_never_spends(client, make_user, db):
    from agora.modules.agents import runtime

    peer = make_user("Peer3")
    sys_agent = runtime.create_agent(db, "group_assistant", "Sys")
    db.commit()
    body = {"seller_id": peer.id, "title": "t", "purpose": "dataset", "milestones": MS}
    assert client.post("/v1/escrow/deals", json=body, headers=auth(sys_agent.user_id)).status_code == 403
