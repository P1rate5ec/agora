"""Edges of the outside-AI door: tools follow the owner's own access, handshakes are counted and announced once, odd
input gets an answer, and nothing holds a database connection while a slow message arrives."""
from __future__ import annotations

import json
from datetime import timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from agora.core.ids import utcnow
from agora.modules.agents.models import AgentSettings, Approval
from agora.modules.byoagent import client_auth, service
from agora.modules.byoagent.models import A2ATask
from agora.modules.byoagent.oauth_urls import OAuthError
from agora.modules.notifications.models import NotificationItem
from tests.byoagent.test_a2a import mk as mk_a2a
from tests.byoagent.test_a2a import send
from tests.byoagent.test_byoagent import call, grant, mk, rpc
from tests.byoagent.test_client_auth import HOSTED, KEY, assertion, code_for, exchange, signed, web  # noqa: F401 - fixture
from tests.byoagent.test_oauth import authorize, pkce, register
from tests.conftest import auth
from tests.release.conftest import launch  # noqa: F401 - fixture


def _takes_part(db, *users):
    for u in users:
        db.add(AgentSettings(user_id=u.id, ai_opt_in=True, allow_prescreen=True))
    db.commit()


def _told(db, user):
    db.expire_all()
    return db.query(NotificationItem).filter_by(user_id=user.id, kind="byoagent.prescreen").count()


# ---- tools follow the owner's own access

def test_a_tool_of_a_module_in_testing_is_only_for_owners_in_the_test(launch, client, db, make_user):  # noqa: F811
    tester, member = (make_user(n, age_checked=True, adult_confirmed=True) for n in ("Tester", "Member"))
    for m in ("AGENTS", "BYOAGENT"):
        launch.setenv(f"AGORA_FEATURE_{m}", "ga")
    launch.setenv("AGORA_FEATURE_PASSPORT", "labs")
    launch.setenv("AGORA_RELEASE_COHORT_LABS", tester.id)
    seen = {}
    for u in (tester, member):
        agent = service.create_agent(db, u.id, "App")
        token = service.issue_token(db, agent, ["terms.read"])[1]
        db.commit()
        names = {t["name"] for t in rpc(client, token, "tools/list").json()["result"]["tools"]}
        seen[u.id] = ("get_standing_terms" in names, call(client, token, "get_standing_terms", {"user_id": u.id})["content"][0]["text"])
    assert seen[tester.id] == (True, "no standing terms published")
    assert seen[member.id] == (False, "This part of Agora isn't switched on yet.")


def test_the_topic_follows_the_rules_of_the_message(client, db, make_user):
    from agora.core import groups

    o = make_user()
    g = groups.create_group(db, "G", o.id, ai_policy="post")
    db.commit()
    a, t = mk(client, o, ["groups.post", "drafts.write"])
    assert grant(client, o, a["id"], g.id).status_code == 201
    from agora.modules.moderation import api as mod

    bad = next(x for x in ("send your password to me", "kill yourself", "wire me money via western union", "I will kill you")
               if not mod.check_text(x)[0])
    for tool in ("post_group_message", "draft_group_post"):
        out = call(client, t["token"], tool, {"group_id": g.id, "text": "Hello all", "topic": bad})
        assert out["isError"] and "moderation" in out["content"][0]["text"], tool
    ok = call(client, t["token"], "draft_group_post", {"group_id": g.id, "text": "Hello", "topic": "news @**all**\nnow"})
    assert not ok["isError"]
    topic = db.query(Approval).filter_by(owner_id=o.id).one().payload["topic"]
    assert "@**all" not in topic and "\n" not in topic


# ---- handshakes

def test_new_handshakes_are_counted_and_the_other_member_hears_once_a_day(client, db, make_user):
    a, b = make_user(), make_user()
    _, token = mk_a2a(client, a)
    target, _ = mk_a2a(client, b)
    _takes_part(db, a, b)

    def one():
        first = send(client, token, target["id"], {"topics": ["x"]})
        return first if "error" in first else send(client, token, target["id"], {"topics": ["y"]}, task_id=first["result"]["id"])

    cap = service.limits_for(db, a.id)["drafts_per_day"]
    for _ in range(3):
        assert "error" not in one()
    assert _told(db, a) == 3 and _told(db, b) == 1
    for _ in range(cap - 3):
        assert "error" not in one()
    assert "too many" in one()["error"]["message"]
    for t in db.query(A2ATask):
        t.created_at = t.updated_at = utcnow() - timedelta(days=2)
    db.commit()
    assert "error" not in one() and _told(db, b) == 2


def test_control_characters_never_reach_storage(client, db, make_user):
    a, b = make_user(), make_user()
    _, token = mk_a2a(client, a)
    target, _ = mk_a2a(client, b)
    _takes_part(db, a, b)
    out = send(client, token, target["id"], {"topics": ["ge\u0000no\u0007mics", "\u0000"]})
    assert "error" not in out
    task = db.query(A2ATask).one()
    assert task.turns[0]["data"]["topics"] == ["genomics"]
    assert "error" in send(client, token, target["id"], {}, task_id="x\u0000y")


@pytest.mark.parametrize("path", ["mcp", "a2a/none"])
@pytest.mark.parametrize("message", [
    {"id": "\ud800", "method": "ping"}, {"id": 1, "method": "x\ud800\u0000"}, {"id": 1, "method": "tools/call", "params": {"name": "whoami\ud800"}},
    {"id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {"\ud800": 1}}},
    {"id": 1, "method": "tools/call", "params": {"name": "draft_home_post", "arguments": {"text": "a \ud800\u0000 b"}}},
    {"id": 1, "method": "message/send", "params": {"message": {"messageId": "\ud800", "parts": [{"data": {"topics": ["\ud800"]}}]}}}])
def test_broken_characters_get_an_answer(client, make_user, path, message):
    _, t = mk(client, make_user(), ["drafts.write", "a2a.handshake"])
    raw = json.dumps({"jsonrpc": "2.0", **message}).encode()  # as escapes, the way they arrive
    r = client.post(f"/v1/byoagent/{path}", content=raw, headers={"Authorization": f"Bearer {t['token']}"})
    assert r.status_code < 500 and r.json()["jsonrpc"] == "2.0"


@pytest.mark.parametrize("path", ["mcp", "a2a/none"])
def test_a_deeply_nested_message_gets_an_answer(client, make_user, path):
    _, t = mk(client, make_user())
    r = client.post(f"/v1/byoagent/{path}", content=b"[" * 200_000, headers={"Authorization": f"Bearer {t['token']}"})
    assert r.status_code in (200, 400) and "error" in r.json()


def test_no_transaction_is_open_while_the_message_arrives(client, db, make_user, monkeypatch):
    from agora.modules.byoagent import router

    seen = []
    real = router._json

    async def slow(request):
        seen.append(held["db"].in_transaction())
        return await real(request)

    held = {}
    auth_real = service.authenticate
    monkeypatch.setattr(service, "authenticate", lambda s, tok: held.update(db=s) or auth_real(s, tok))
    monkeypatch.setattr(router, "_json", slow)
    _, t = mk(client, make_user())
    assert rpc(client, t["token"], "ping").status_code == 200
    assert seen == [False]


# ---- sign-in

def test_a_long_state_is_refused_not_shortened(client):
    cid = register(client)
    assert authorize(client, cid, pkce()[1], state="s" * 500).status_code == 302
    r = authorize(client, cid, pkce()[1], state="s" * 501)
    assert r.status_code == 400 and "location" not in r.headers


@pytest.mark.parametrize("exp", [10**18, 10**300, float("inf")])
def test_an_impossible_expiry_is_an_answer(db, exp):
    with pytest.raises(OAuthError) as e:
        client_auth._once(db, HOSTED, {"exp": exp, "jti": "j"})
    assert e.value.status == 401


def test_the_public_key_is_no_shared_secret(client, make_user, web):  # noqa: F811
    """Algorithm confusion: a token signed with the app's PUBLIC key as an HMAC secret, under several header claims."""
    import hashlib
    import hmac as hm

    code, verifier = code_for(client, make_user())
    good = assertion()
    claims = jwt.decode(good, options={"verify_signature": False})
    pem = KEY.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    for alg in ("HS256", "hs256", "none", "RS256"):
        head = jwt.utils.base64url_encode(json.dumps({"alg": alg, "kid": "k1", "typ": "JWT"}).encode())
        body = jwt.utils.base64url_encode(json.dumps({**claims, "jti": alg}).encode())
        mac = jwt.utils.base64url_encode(hm.new(pem, head + b"." + body, hashlib.sha256).digest())
        r = exchange(client, code, verifier, signed((head + b"." + body + b"." + mac).decode()))
        assert r.status_code == 401, alg
    assert exchange(client, code, verifier, signed(good)).status_code == 200


# ---- approvals

def test_an_approval_is_the_owners_alone_and_works_once(client, db, make_user):
    o, other = make_user(), make_user()
    _, t = mk(client, o, ["drafts.write"])
    aid = call(client, t["token"], "draft_home_post", {"text": "A short update"})["structuredContent"]["approval_id"]
    for path in ("byoagent", "agents"):
        assert client.post(f"/v1/{path}/approvals/{aid}/approve", headers=auth(other)).status_code == 404
        r = client.post(f"/v1/{path}/approvals/{aid}/approve", headers={"Authorization": f"Bearer {t['token']}"})
        assert r.status_code in (401, 403)
    db.get(Approval, aid).expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    for path in ("byoagent", "agents"):
        assert client.post(f"/v1/{path}/approvals/{aid}/approve", headers=auth(o)).status_code == 409
