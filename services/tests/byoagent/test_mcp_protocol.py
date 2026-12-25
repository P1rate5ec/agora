"""What each MCP revision requires on the wire, tool metadata, and what happens when a tool fails."""
from __future__ import annotations

import base64

import pytest

from agora.core.models import Group
from agora.modules.byoagent import mcp as server
from agora.modules.byoagent import protocol
from agora.modules.byoagent.models import ByoAudit
from agora.modules.byoagent.toolspec import Tool, obj, problem
from tests.byoagent.test_byoagent import ALL, call, mk, rpc

NEW = "2026-07-28"
NAMESPACE = "io.modelcontextprotocol/"
META = {NAMESPACE + "protocolVersion": NEW, NAMESPACE + "clientCapabilities": {}, NAMESPACE + "clientInfo": {"name": "t", "version": "1"}}


def modern(client, token, method, params=None, drop=(), meta=META, **over):
    headers = {"Authorization": f"Bearer {token}", "MCP-Protocol-Version": NEW, "Mcp-Method": method}
    if method == "tools/call":
        headers["Mcp-Name"] = (params or {}).get("name", "")
    headers = {k: v for k, v in {**headers, **over}.items() if k not in drop}
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": {**(params or {}), **({"_meta": meta} if meta is not None else {})}}
    return client.post("/v1/byoagent/mcp", json=body, headers=headers)


@pytest.fixture
def token(client, make_user):
    return mk(client, make_user(), ALL)[1]["token"]


def test_modern_discover_list_and_call(client, token):
    d = modern(client, token, "server/discover")
    out = d.json()["result"]
    assert d.status_code == 200 and out["supportedVersions"][0] == NEW and "2025-11-25" in out["supportedVersions"]
    assert out["resultType"] == "complete" and "whoami" in out["instructions"] and out["cacheScope"] == "private"
    assert out["_meta"][NAMESPACE + "serverInfo"]["name"] == "agora"
    tools = modern(client, token, "tools/list").json()["result"]["tools"]
    assert tools == modern(client, token, "tools/list").json()["result"]["tools"]
    r = modern(client, token, "tools/call", {"name": "whoami", "arguments": {}})
    assert r.status_code == 200 and not r.json()["result"]["isError"]
    encoded = "=?base64?" + base64.b64encode(b"whoami").decode() + "?="
    assert modern(client, token, "tools/call", {"name": "whoami"}, **{"Mcp-Name": encoded}).status_code == 200


@pytest.mark.parametrize(("over", "code"), [
    ({"Mcp-Method": "tools/list"}, -32020), ({"Mcp-Name": "search_people"}, -32020), ({"Mcp-Name": "WhoAmI"}, -32020),
    ({"MCP-Protocol-Version": "2025-11-25"}, -32020), ({"drop": ("Mcp-Method",)}, -32020), ({"drop": ("Mcp-Name",)}, -32020),
    ({"drop": ("MCP-Protocol-Version",)}, -32020), ({"Mcp-Name": "=?base64?%%%?="}, -32020), ({"meta": None}, -32602),
    ({"meta": {NAMESPACE + "protocolVersion": NEW}}, -32602),
    ({"meta": {**META, NAMESPACE + "protocolVersion": "2030-01-01"}, "MCP-Protocol-Version": "2030-01-01"}, -32022)])
def test_modern_mismatch_is_refused_before_the_tool_runs(client, token, db, over, code):
    r = modern(client, token, "tools/call", {"name": "whoami"}, **over)
    assert r.status_code == 400 and r.json()["error"]["code"] == code, r.text
    assert db.query(ByoAudit).filter_by(action="call").count() == 0


def test_unsupported_version_names_the_supported_ones(client, token):
    for version in ("1999-01-01", "2025-03-26"):
        r = client.post("/v1/byoagent/mcp", headers={"Authorization": f"Bearer {token}", "MCP-Protocol-Version": version},
                        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert r.status_code == 400 and r.json()["error"]["data"] == {"supported": list(protocol.SUPPORTED), "requested": version}
    r = modern(client, token, "initialize", {"protocolVersion": NEW})
    assert r.status_code == 400 and "2025-11-25" in r.json()["error"]["data"]["supported"]


def test_unknown_method_status_and_removed_ping(client, token):
    for method in ("nope", "ping", "resources/list"):
        r = modern(client, token, method)
        assert r.status_code == 404 and r.json()["error"]["code"] == -32601
    old = rpc(client, token, "nope")
    assert old.status_code == 200 and old.json()["error"]["code"] == -32601


def test_initialize_never_offers_the_revision_without_a_handshake(client, token):
    for wanted, got in ((NEW, "2025-11-25"), ("2025-06-18", "2025-06-18"), ("2025-03-26", "2025-11-25"), (None, "2025-11-25")):
        assert rpc(client, token, "initialize", {"protocolVersion": wanted}).json()["result"]["protocolVersion"] == got


def test_malformed_and_other_http_methods(client, token):
    h = {"Authorization": f"Bearer {token}"}
    assert client.post("/v1/byoagent/mcp", content=b"{", headers=h).status_code == 400
    r = client.post("/v1/byoagent/mcp", json={"jsonrpc": "2.0", "id": {"a": 1}, "method": "ping"}, headers=h)
    assert r.status_code == 400 and r.json()["error"]["code"] == -32600 and r.json()["id"] is None
    assert client.post("/v1/byoagent/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=h).status_code == 202
    assert client.get("/v1/byoagent/mcp").status_code == 405 and client.delete("/v1/byoagent/mcp").status_code == 405
    assert client.post("/v1/byoagent/mcp", content=b"[" + b" " * 300_000 + b"]", headers=h).status_code == 413


def test_origin(client, token, monkeypatch):
    def status(origin):
        return client.post("/v1/byoagent/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
                           headers={"Authorization": f"Bearer {token}", "Origin": origin}).status_code

    for bad in ("https://evil.example", "null", "chrome-extension://abcdef", "http://localhost:9999"):
        assert status(bad) == 403, bad
    for fine in ("http://localhost:8000", "vscode-file://vscode-app"):
        assert status(fine) == 200, fine
    monkeypatch.setenv("AGORA_MCP_ALLOWED_ORIGINS", "https://client.example, https://two.example")
    assert status("https://client.example") == 200 and status("https://two.example") == 200 and status("https://evil.example") == 403


def test_every_tool_says_what_it_does(client, token):
    tools = {t.name: t for t in server.TOOLS}
    assert len(tools) == len(server.TOOLS)
    for t in tools.values():
        a = t.annotations()
        assert a["title"] == t.title and len(t.title) < 50 and a["destructiveHint"] is False and a["readOnlyHint"] is t.read_only
        assert t.schema["additionalProperties"] is False and t.output["type"] == "object"
        assert all("description" in p or p.get("type") == "boolean" or "maxLength" in p for p in t.schema["properties"].values()), t.name
    assert tools["post_group_message"].open_world and not tools["post_group_message"].read_only
    assert not tools["draft_group_post"].read_only and not tools["draft_group_post"].open_world
    listed = rpc(client, token, "tools/list").json()["result"]["tools"]
    first = next(t for t in listed if t["name"] == "search_people")
    assert first["title"] == "Search people" and first["outputSchema"]["required"]
    assert first["securitySchemes"] == [{"type": "oauth2", "scopes": ["people.search"]}] == first["_meta"]["securitySchemes"]


def test_missing_permission_answers_403_with_what_to_ask_for(client, make_user, db):
    _, t = mk(client, make_user(), ["groups.read"])
    r = rpc(client, t["token"], "tools/call", {"name": "search_people", "arguments": {"query": "x"}})
    header = r.headers["www-authenticate"]
    assert r.status_code == 403 and 'error="insufficient_scope"' in header and 'scope="groups.read people.search"' in header
    assert "resource_metadata=" in header and "error_description=" in header
    out = r.json()["result"]
    assert out["isError"] and "missing scope people.search" in out["content"][0]["text"] and out["_meta"]["mcp/www_authenticate"] == [header]
    assert db.query(ByoAudit).filter_by(action="call", outcome="denied").count() == 1
    who = call(client, t["token"], "whoami")["structuredContent"]
    assert {"tool": "search_people", "what": "Search people", "permission": "people.search"} in who["not_allowed_yet"]


@pytest.mark.parametrize(("args", "says"), [({}, '"query" is required'), ({"query": " "}, '"query" is required'), ({"query": 3}, '"query" must be text'),
                                            ({"query": "a", "limit": "abc"}, '"limit" must be a whole number'), ({"query": "a", "limit": 0}, "between 1 and 20"),
                                            ({"query": "a", "limit": True}, "whole number"), ({"query": "a", "nope": 1}, "unknown argument"),
                                            ({"query": "a" * 301}, "too long")])
def test_bad_arguments_say_which_field(client, token, args, says):
    out = call(client, token, "search_people", args)
    assert out["isError"] and says in out["content"][0]["text"]


def test_null_for_an_optional_argument_is_fine(client, token):
    assert not call(client, token, "search_people", {"query": "biology", "limit": None})["isError"]


def test_unknown_tool_and_bad_arguments_shape(client, token):
    assert rpc(client, token, "tools/call", {"name": "nope"}).json()["error"]["code"] == -32602
    assert rpc(client, token, "tools/call", {"name": "whoami", "arguments": [1]}).json()["error"]["code"] == -32602


@pytest.fixture
def broken(monkeypatch):
    """A tool that writes a row, then fails in the way asked for."""
    def install(exc):
        def fn(db, p, a):
            db.add(Group(name="half done", created_by=p.owner_id))
            db.flush()
            raise exc

        tool = Tool("whoami", "T", "", "d", fn, obj({}), read_only=False)
        monkeypatch.setitem(server.BY_NAME, "whoami", tool)
    return install


def test_failed_tool_leaves_nothing_behind_and_is_counted(client, token, db, broken):
    from fastapi import HTTPException

    from agora.core.release_gate import FeatureUnavailable

    for exc, text, outcome in ((RuntimeError("secret detail"), server.FAILED, "error"), (HTTPException(500, "secret detail"), server.FAILED, "error"),
                               (HTTPException(409, "already there"), "already there", "denied"), (FeatureUnavailable("agents"), server.NOT_ON, "denied")):
        broken(exc)
        r = rpc(client, token, "tools/call", {"name": "whoami"})
        assert r.status_code == 200 and r.json()["result"]["isError"] and r.json()["result"]["content"][0]["text"] == text
        db.expire_all()
        assert db.query(Group).filter_by(name="half done").count() == 0
        assert db.query(ByoAudit).filter_by(action="call", outcome=outcome).count() >= 1
    assert db.query(ByoAudit).filter_by(action="call").count() == 4


def test_tools_of_a_part_that_is_off_are_hidden_and_say_so(client, token, monkeypatch):
    from agora.core import release

    real = release.is_running
    monkeypatch.setattr(release, "is_running", lambda m: m not in ("agents", "passport") and real(m))
    names = {t["name"] for t in rpc(client, token, "tools/list").json()["result"]["tools"]}
    assert "whoami" in names and not names & {"read_group_messages", "get_standing_terms", "draft_connect_request", "prescreen_person"}
    out = call(client, token, "get_standing_terms", {"user_id": "x"})
    assert out["isError"] and out["content"][0]["text"] == server.NOT_ON


def check_output(name, structured):
    """The tool's answer fits its own output schema (used by the tool tests)."""
    assert (bad := problem(server.BY_NAME[name].output, structured)) is None, f"{name}: {bad}"
