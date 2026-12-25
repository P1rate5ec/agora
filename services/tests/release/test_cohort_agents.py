"""A cohort (labs/alpha/beta) "Connect your AI": an AI app can find Agora's sign-in and connect for a cohort member, and
its token works; an ordinary member's connected AI meets the same 404 as the member; off is 404 for everything."""
from __future__ import annotations

import json

import pytest

from agora.core import release
from agora.modules.byoagent import service
from tests.byoagent.test_oauth import _fake_cimd, authorize, connect, mcp, pkce, register  # noqa: F401 - fixture
from tests.conftest import auth

NOT_FOUND = b'{"detail":"Not Found"}'
OPEN = [("GET", "/v1/byoagent/oauth/protected-resource"), ("GET", "/v1/byoagent/.well-known/oauth-protected-resource"),
        ("GET", "/v1/byoagent/.well-known/oauth-protected-resource/mcp"), ("GET", "/v1/byoagent/oauth/metadata"),
        ("GET", "/v1/byoagent/oauth/.well-known/oauth-authorization-server"),
        ("GET", "/v1/byoagent/oauth/.well-known/openid-configuration"), ("GET", "/v1/byoagent/oauth/authorize"),
        ("POST", "/v1/byoagent/oauth/register"), ("POST", "/v1/byoagent/oauth/token"),
        ("POST", "/v1/byoagent/oauth/revoke"), ("GET", "/v1/byoagent/mcp"), ("POST", "/v1/byoagent/mcp"),
        ("GET", "/v1/byoagent/a2a/x/agent-card.json"), ("POST", "/v1/byoagent/a2a/x")]


@pytest.fixture
def people(launch, make_user):
    tester = make_user("Tester", age_checked=True, adult_confirmed=True)
    member = make_user("Member", age_checked=True, adult_confirmed=True)
    launch.setenv("AGORA_RELEASE_COHORT_LABS", tester.id)
    return tester, member


def _switch(launch, channel: str) -> None:
    launch.setenv("AGORA_FEATURE_AGENTS", channel)
    launch.setenv("AGORA_FEATURE_BYOAGENT", channel)


def _token(db, owner) -> str:
    agent = service.create_agent(db, owner.id, "App")
    secret = service.issue_token(db, agent, ["profile.read"])[1]
    db.commit()
    return secret


@pytest.mark.parametrize("channel", ["labs", "alpha", "beta"])
def test_a_cohort_member_connects_an_ai_app_end_to_end(launch, client, people, channel):
    _switch(launch, channel)
    tester, _ = people
    r = client.post("/v1/byoagent/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r.status_code == 401 and "resource_metadata=" in r.headers["www-authenticate"]
    _, tok, _, _ = connect(client, tester)
    out = mcp(client, tok["access_token"])
    assert out.status_code == 200 and out.json()["result"]["tools"]


def test_an_ordinary_member_cannot_approve_and_their_ai_is_refused(launch, client, db, people):
    tester, member = people
    _switch(launch, "ga")
    theirs, ours = _token(db, member), _token(db, tester)
    assert mcp(client, theirs).status_code == 200
    _switch(launch, "labs")  # back from ga: tokens outside the cohort stop, the cohort's go on
    refused = mcp(client, theirs)
    assert refused.status_code == 404 and json.loads(refused.content) == json.loads(NOT_FOUND)
    assert "www-authenticate" not in refused.headers
    assert mcp(client, ours).status_code == 200
    r = authorize(client, register(client), pkce()[1])
    req = r.headers["location"].split("request=")[1].split("&")[0]
    for path in (f"/v1/byoagent/oauth/requests/{req}/approve", "/v1/byoagent/agents"):
        assert client.post(path, json={"name": "x"}, headers=auth(member)).status_code == 404
    launch.setenv("AGORA_FEATURE_COHORT_BYOAGENT", member.id)
    assert mcp(client, theirs).status_code == 200


def test_an_unknown_agent_token_gets_the_sign_in_challenge(launch, client, people):
    _switch(launch, "labs")
    r = mcp(client, "agt_" + "x" * 43)
    assert r.status_code == 401 and 'error="invalid_token"' in r.headers["www-authenticate"]


def test_a_failing_token_check_denies(launch, client, db, people, monkeypatch):
    from agora.modules.byoagent import api

    _switch(launch, "labs")
    tok = _token(db, people[0])

    def boom(*_a):
        raise RuntimeError("x")

    monkeypatch.setattr(api, "authenticate_agent_token", boom)
    assert mcp(client, tok).status_code == 404


def _shape(r) -> tuple:
    drop = {"x-request-id", "date"}
    return r.status_code, r.content, sorted((k, v) for k, v in r.headers.items() if k not in drop)


@pytest.mark.parametrize("env", [{}, {"AGORA_FEATURE_BYOAGENT": "labs"}])  # the second: agents, which it needs, is off
def test_while_off_every_sign_in_route_looks_like_an_unknown_one(launch, client, db, people, env):
    for k, v in env.items():
        launch.setenv(k, v)
    assert release.channel("byoagent") == "off"
    tok = _token(db, people[0])
    for method, path in OPEN:
        for headers in ({}, {"Authorization": f"Bearer {tok}"}, auth(people[0], "admin")):
            got = _shape(client.request(method, path, headers=headers, content=b"{}"))
            assert got == _shape(client.request(method, "/v1/nosuch/thing", headers=headers, content=b"{}")), path
            assert got[1] == NOT_FOUND


def test_open_routes_are_exactly_the_modules_routes_without_a_member(launch, client):
    """Every other byoagent route needs a member: a route added without one is not opened by accident."""
    _switch(launch, "labs")
    from tests.release.test_off_exhaustive import _routes

    listed = {(m, p) for m, p in OPEN}
    for _kind, method, path in _routes("byoagent"):
        if (method, path) in listed:
            assert client.request(method, path, content=b"{}").content != NOT_FOUND, path
        else:
            assert client.request(method, path, content=b"{}").content == NOT_FOUND, (method, path)
