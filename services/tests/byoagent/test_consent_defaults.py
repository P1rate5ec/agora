"""Least privilege at sign-in, one grant per app, permissions changed later, and idle apps making room."""
from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from agora.modules.byoagent import oauth, service
from agora.modules.byoagent.models import ByoAgent, OAuthGrant, OAuthRefresh
from tests.byoagent.test_oauth import authorize, connect, mcp, pkce, register
from tests.conftest import auth


def _request(client, cid, **extra):
    r = authorize(client, cid, pkce()[1], **extra)
    return parse_qs(urlparse(r.headers["location"]).query)["request"][0]


def test_sensitive_permissions_are_flagged_and_never_ticked(client, make_user, db):
    owner, cid = make_user(), register(client)
    rid = _request(client, cid, scope="groups.read groups.post a2a.handshake connections.read requests.read")
    seen = client.get(f"/v1/byoagent/oauth/requests/{rid}", headers=auth(owner)).json()
    rows = {s["scope"]: s for s in seen["scopes"] + seen["optional_scopes"]}
    assert set(rows) == set(service.SCOPES)
    for scope in ("groups.post", "a2a.handshake", "connections.read", "requests.read"):
        assert rows[scope]["sensitive"] and not rows[scope]["default"]
    assert rows["groups.read"]["default"] and rows["groups.read"]["label"] and not rows["groups.read"]["sensitive"]
    assert client.post(f"/v1/byoagent/oauth/requests/{rid}/approve", json={}, headers=auth(owner)).status_code == 200
    assert db.execute(select(OAuthGrant.scopes).where(OAuthGrant.owner_id == owner.id)).scalar_one() == ["groups.read"]


def test_only_sensitive_asked_and_nothing_ticked_is_refused_and_stays_open(client, make_user):
    owner, cid = make_user(), register(client)
    rid = _request(client, cid, scope="groups.post")
    r = client.post(f"/v1/byoagent/oauth/requests/{rid}/approve", json={}, headers=auth(owner))
    assert r.status_code == 400 and r.json()["error"] == "invalid_scope"
    assert client.post(f"/v1/byoagent/oauth/requests/{rid}/approve", json={"scopes": ["groups.post"]}, headers=auth(owner)).status_code == 200
    again = client.post(f"/v1/byoagent/oauth/requests/{rid}/approve", json={"scopes": ["groups.post"]}, headers=auth(owner))
    assert again.status_code in (404, 409)


def test_one_grant_per_member_and_app(client, make_user, db):
    owner = make_user()
    cid, _, _, _ = connect(client, owner)
    connect(client, owner, client_id=cid)
    g = db.execute(select(OAuthGrant).where(OAuthGrant.owner_id == owner.id)).scalar_one()
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(OAuthGrant(owner_id=owner.id, client_id=cid, agent_id=g.agent_id))
        db.flush()


def test_losing_a_first_approval_race_uses_the_winners_grant(client, make_user, db, monkeypatch):
    """A parallel approval inserts the grant between our look and our insert."""
    owner, cid = make_user(), register(client)
    rid = _request(client, cid)
    real, raced = oauth._new_agent, []

    def new_agent(s, owner_id, c):
        if not raced:
            raced.append(1)
            agent = real(s, owner_id, c)
            s.add(OAuthGrant(owner_id=owner_id, client_id=c.client_id, agent_id=agent.id, scopes=[]))
            s.flush()
            raise IntegrityError("x", {}, Exception("the row is there now"))
        return real(s, owner_id, c)

    monkeypatch.setattr(oauth, "_new_agent", new_agent)
    assert client.post(f"/v1/byoagent/oauth/requests/{rid}/approve", json={}, headers=auth(owner)).status_code == 200
    db.expire_all()
    assert len(db.execute(select(OAuthGrant).where(OAuthGrant.owner_id == owner.id)).scalars().all()) == 1


def test_permissions_change_at_once_both_ways(client, make_user):
    owner = make_user()
    _, tok, _, _ = connect(client, owner, scopes=["groups.read"])
    conn = client.get("/v1/byoagent/connections", headers=auth(owner)).json()[0]
    assert conn["permissions"][0]["label"] and conn["groups"] == [] and conn["pending_drafts"] == 0

    def names():
        return {t["name"] for t in mcp(client, tok["access_token"]).json()["result"]["tools"]}

    assert "search_people" not in names()
    url = f"/v1/byoagent/connections/{conn['grant_id']}"
    r = client.patch(url, json={"scopes": ["people.search"]}, headers=auth(owner))
    assert r.status_code == 200 and r.json()["scopes"] == ["people.search"]
    assert "search_people" in names() and "list_my_groups" not in names()
    assert client.patch(url, json={"scopes": []}, headers=auth(owner)).status_code == 400
    assert client.patch(url, json={"scopes": ["root"]}, headers=auth(owner)).status_code == 400
    assert client.patch(url, json={"scopes": ["groups.read"]}, headers=auth(make_user())).status_code == 404


def test_idle_apps_make_room_and_a_full_list_says_what_to_do(client, make_user, db, monkeypatch):
    from agora.modules.byoagent import plans

    monkeypatch.setitem(plans.PLANS["individual"], "max_agents", 1)
    owner = make_user()
    connect(client, owner)
    rid = _request(client, register(client, name="Second"))
    url = f"/v1/byoagent/oauth/requests/{rid}/approve"
    r = client.post(url, json={}, headers=auth(owner))
    assert r.status_code == 400 and r.json()["error"] == "too_many_connections" and "Disconnect one" in r.json()["error_description"]
    for row in db.execute(select(OAuthRefresh)).scalars():  # the first app's sign-in ran out
        row.expires_at = row.expires_at.replace(year=2020)
    db.commit()
    assert client.post(url, json={}, headers=auth(owner)).status_code == 200
    db.expire_all()
    active = db.execute(select(ByoAgent.name).where(ByoAgent.owner_id == owner.id, ByoAgent.status == "active")).scalars().all()
    assert active == ["Second"]


def test_lookalike_names_are_flagged(client, make_user):
    r = client.post("/v1/byoagent/oauth/register", json={"client_name": "\u0410g\u043era helper", "redirect_uris": ["https://x.example/cb"]})
    assert r.status_code == 400 and r.json()["error"] == "invalid_client_metadata"
