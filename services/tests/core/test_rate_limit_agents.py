"""Outside AI agents behind one provider address: each accepted token has its own budget; a token nobody accepted
counts per address like any anonymous request and is refused before it reaches the database."""
from __future__ import annotations

import secrets

import pytest
from sqlalchemy import event

from agora.core.agentlimits import KnownTokens, agent_call_key
from agora.modules.byoagent import service
from tests.core.test_rate_limit_keys import _post_from, app_with  # noqa: F401 - fixture

MCP = "/v1/byoagent/mcp"
EGRESS = "203.0.113.9"
PING = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}


@pytest.fixture
def agents(db, make_user):
    def make(n: int) -> list[str]:
        out = []
        for i in range(n):
            owner = make_user(f"Owner {i}", age_checked=True, adult_confirmed=True)
            agent = service.create_agent(db, owner.id, f"App {i}")
            out.append(service.issue_token(db, agent, ["profile.read"])[1])
        db.commit()
        return out

    return make


def _call(app, token: str, host: str = EGRESS) -> int:
    return _post_from(app, host, MCP, json=PING, headers={"Authorization": f"Bearer {token}"})


def _fake() -> str:
    return "agt_" + secrets.token_urlsafe(32)


def test_accepted_tokens_behind_one_address_do_not_share_a_budget(app_with, agents):  # noqa: F811
    app = app_with(AGORA_ANON_RATE_LIMIT_PER_MINUTE="5", AGORA_IP_RATE_LIMIT_PER_MINUTE="6",
                   AGORA_AGENT_TOKEN_RATE_LIMIT_PER_MINUTE="4")
    tokens = agents(5)
    assert [_call(app, t) for t in tokens] == [200] * 5  # the first call of each is counted per address
    for t in tokens:
        assert [_call(app, t) for _ in range(5)] == [200] * 4 + [429]


def test_accepted_tokens_have_a_ceiling_per_address(app_with, agents):  # noqa: F811
    app = app_with(AGORA_AGENT_IP_RATE_LIMIT_PER_MINUTE="3")
    a, b = agents(2)
    assert [_call(app, a), _call(app, b)] == [200, 200]
    assert [_call(app, a), _call(app, b), _call(app, a), _call(app, b)] == [200, 200, 200, 429]
    assert _call(app, a, "203.0.113.10") == 200


def test_invented_tokens_share_the_anonymous_budget_and_stop_before_the_database(app_with, agents, db):  # noqa: F811
    app = app_with(AGORA_ANON_RATE_LIMIT_PER_MINUTE="4")
    good = agents(1)[0]
    assert _call(app, good) == 200
    seen: list[str] = []
    engine = db.get_bind()

    def count(_c, _cur, statement, *_a) -> None:
        if "byoagent_tokens" in statement:
            seen.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        codes = [_call(app, _fake()) for _ in range(12)]
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert codes == [401] * 3 + [429] * 9 and len(seen) == 3
    assert _call(app, good) == 200  # a flood from the same address does not lock out a token already accepted


def test_a_revoked_token_goes_back_to_the_anonymous_budget(app_with, agents, db):  # noqa: F811
    from agora.modules.byoagent.models import ByoToken

    app = app_with(AGORA_ANON_RATE_LIMIT_PER_MINUTE="3")
    t = agents(1)[0]
    assert [_call(app, t) for _ in range(6)] == [200] * 6
    row = db.query(ByoToken).one()
    service.revoke_token(db, row.owner_id, row.id)
    db.commit()
    assert [_call(app, t) for _ in range(4)] == [401, 401, 429, 429]


def test_only_well_formed_tokens_on_agent_routes_are_keyed():
    bearer = "Bearer " + _fake()
    key = agent_call_key("POST", MCP, bearer)
    assert key and "agt_" not in key and key == agent_call_key("POST", "/v1/byoagent/a2a/abc", bearer)
    assert key != agent_call_key("POST", MCP, "Bearer " + _fake())
    for method, path, header in (("GET", MCP, bearer), ("POST", "/v1/byoagent/agents", bearer),
                                 ("POST", "/v1/profile/me", bearer), ("POST", MCP, None), ("POST", MCP, "Bearer agt_x"),
                                 ("POST", MCP, "Bearer dev:u1"), ("POST", MCP, "Basic agt_" + "a" * 40),
                                 ("POST", "/v1/byoagent/a2a/abc/agent-card.json", bearer)):
        assert agent_call_key(method, path, header) is None, (method, path)


def test_known_tokens_are_bounded_and_expire():
    k = KnownTokens(max_keys=2)
    for x in ("a", "b", "c"):
        k.add(x)
    assert len(k) == 2 and "a" not in k and "c" in k
    k.discard("c")
    assert "c" not in k
    old = KnownTokens(ttl=0)
    old.add("a")
    assert "a" not in old
