"""What the official MCP client library does against a new server, step by step and without a network: it only knows the
server's URL and finds everything else in what Agora answers. Run for the current and the older revision."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

import pytest

from agora.modules.byoagent.toolspec import problem
from tests.byoagent.test_mcp_protocol import META, NEW
from tests.byoagent.test_oauth import MCP, pkce
from tests.conftest import auth

LOCAL = "http://127.0.0.1:33999/callback"


class Client:
    """A minimal MCP client: discovery, registration, PKCE, code exchange, refresh, requests."""

    def __init__(self, http, version):
        self.http, self.version, self.token, self.refresh = http, version, "", ""

    def path(self, url):
        assert url.startswith("http://localhost:8000/"), url
        return url.removeprefix("http://localhost:8000")

    def request(self, method, params=None):
        headers, params = {"Authorization": f"Bearer {self.token}"} if self.token else {}, dict(params or {})
        if self.version == NEW:
            headers |= {"MCP-Protocol-Version": NEW, "Mcp-Method": method} | ({"Mcp-Name": params["name"]} if method == "tools/call" else {})
            params["_meta"] = META
        elif method != "initialize":
            headers["MCP-Protocol-Version"] = self.version
        return self.http.post(self.path(MCP), json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                              headers={**headers, "Accept": "application/json, text/event-stream"})

    def sign_in(self, owner, refused, scopes=None):
        challenge = refused.headers["www-authenticate"]
        prm = self.http.get(self.path(re.search(r'resource_metadata="([^"]+)"', challenge)[1])).json()
        assert prm["resource"] == MCP
        meta = self.http.get(self.path(prm["authorization_servers"][0]) + "/.well-known/oauth-authorization-server").json()
        assert meta["issuer"] == prm["authorization_servers"][0] and "S256" in meta["code_challenge_methods_supported"]
        reg = self.http.post(self.path(meta["registration_endpoint"]), json={
            "client_name": "Flow test", "redirect_uris": [LOCAL], "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
            "token_endpoint_auth_method": "none", "scope": re.search(r'scope="([^"]+)"', challenge)[1]}).json()
        verifier, code_challenge = pkce()
        r = self.http.get(self.path(meta["authorization_endpoint"]), follow_redirects=False, params={
            "response_type": "code", "client_id": reg["client_id"], "redirect_uri": LOCAL, "state": "s", "code_challenge": code_challenge,
            "code_challenge_method": "S256", "resource": prm["resource"], "scope": re.search(r'scope="([^"]+)"', challenge)[1]})
        rid = parse_qs(urlparse(r.headers["location"]).query)["request"][0]
        back = self.http.post(f"/v1/byoagent/oauth/requests/{rid}/approve", json={"scopes": scopes}, headers=auth(owner)).json()["redirect_to"]
        q = {k: v[0] for k, v in parse_qs(urlparse(back).query).items()}
        assert back.startswith(LOCAL) and q["state"] == "s" and q["iss"] == meta["issuer"]
        self.token_url, self.client_id = self.path(meta["token_endpoint"]), reg["client_id"]
        self.take(self.http.post(self.token_url, data={"grant_type": "authorization_code", "code": q["code"], "redirect_uri": LOCAL,
                                                       "client_id": self.client_id, "code_verifier": verifier, "resource": prm["resource"]}))

    def take(self, r):
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store", r.text
        self.token, self.refresh = r.json()["access_token"], r.json()["refresh_token"]


@pytest.mark.parametrize("version", [NEW, "2025-11-25", "2025-06-18"])
def test_from_a_url_to_a_tool_result(client, make_user, version):
    owner, c = make_user(), Client(client, version)
    hello = "server/discover" if version == NEW else "initialize"
    refused = c.request(hello, {} if version == NEW else {"protocolVersion": version, "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
    assert refused.status_code == 401
    c.sign_in(owner, refused)
    out = c.request(hello, {} if version == NEW else {"protocolVersion": version, "capabilities": {}}).json()["result"]
    assert version in out.get("supportedVersions", [out.get("protocolVersion")]) and "tools" in out["capabilities"]
    tools = {t["name"]: t for t in c.request("tools/list").json()["result"]["tools"]}
    assert "whoami" in tools and "post_group_message" not in tools  # a sensitive permission is never given by default
    for name, args in (("whoami", {}), ("list_my_groups", {}), ("search_people", {"query": "biology"}), ("list_communities", {}), ("search_agora", {"query": "biology"})):
        r = c.request("tools/call", {"name": name, "arguments": args})
        result = r.json()["result"]
        assert r.status_code == 200 and not result["isError"], (name, result)
        assert problem(tools[name]["outputSchema"], result["structuredContent"]) is None, name
    old = c.token
    c.take(client.post(c.token_url, data={"grant_type": "refresh_token", "refresh_token": c.refresh, "client_id": c.client_id}))
    assert c.token != old and c.request("tools/list").status_code == 200
    client.post("/v1/byoagent/oauth/revoke", data={"token": c.refresh})
    assert c.request("tools/list").status_code == 401


def test_the_app_can_ask_for_one_more_permission(client, make_user):
    """403 insufficient_scope names the permission; signing in again with it works."""
    owner, c = make_user(), Client(client, NEW)
    c.sign_in(owner, c.request("tools/list"), ["groups.read"])
    refused = c.request("tools/call", {"name": "search_people", "arguments": {"query": "biology"}})
    assert refused.status_code == 403 and "people.search" in refused.headers["www-authenticate"]
    c.sign_in(owner, refused)
    assert c.request("tools/call", {"name": "search_people", "arguments": {"query": "biology"}}).status_code == 200


def test_what_an_answer_promises_is_already_saved(client, make_user):
    """FastAPI ends the request's own transaction after the answer has left. Here that late commit never happens, and
    every step still finds what the step before it promised."""
    from agora.core import db as core_db

    def late():
        session = core_db.session_factory()()
        try:
            yield session
        finally:
            session.rollback()
            session.close()

    owner, c = make_user(), Client(client, NEW)
    client.app.dependency_overrides[core_db.get_db] = late
    try:
        c.sign_in(owner, c.request("tools/list"))
        assert c.request("tools/list").status_code == 200
        conn = client.get("/v1/byoagent/connections", headers=auth(owner)).json()[0]
        assert client.patch(f"/v1/byoagent/connections/{conn['grant_id']}", json={"scopes": ["groups.read"]}, headers=auth(owner)).status_code == 200
        assert client.get("/v1/byoagent/connections", headers=auth(owner)).json()[0]["scopes"] == ["groups.read"]
        client.delete(f"/v1/byoagent/connections/{conn['grant_id']}", headers=auth(owner))
        assert c.request("tools/list").status_code == 401
    finally:
        client.app.dependency_overrides.pop(core_db.get_db, None)
