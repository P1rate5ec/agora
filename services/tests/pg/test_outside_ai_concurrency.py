"""Outside AIs, approvals and skills on Postgres: parallel requests cannot do a thing twice or pass a limit."""
from __future__ import annotations

import os
import threading
import time

import pytest

from agora.core import groups
from agora.core.ids import utcnow
from agora.modules.agents.models import AgentSettings, Approval
from agora.modules.byoagent import client_auth, service
from agora.modules.byoagent.models import A2ATask, OAuthRefresh
from agora.modules.signedskills import installs, runner
from agora.modules.signedskills import service as service_ss
from tests.byoagent.test_a2a import mk as mk_a2a
from tests.byoagent.test_a2a import send
from tests.byoagent.test_byoagent import call, grant, mk
from tests.byoagent.test_oauth import _fake_cimd, connect, mcp  # noqa: F401 - fixture
from tests.conftest import auth
from tests.pg.test_core_concurrency import _run
from tests.signedskills.helpers import PKG, publish, register

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
N = 8


def _at_once(n, fn):
    return _run(n, lambda _db, i: fn(i))


def test_an_approval_pressed_many_times_posts_once(client, db, make_user, chat):
    o = make_user()
    g = groups.create_group(db, "G", o.id, ai_policy="post")
    db.commit()
    a, t = mk(client, o, ["drafts.write"])
    assert grant(client, o, a["id"], g.id).status_code == 201
    aid = call(client, t["token"], "draft_group_post", {"group_id": g.id, "text": "Only once please"})["structuredContent"]["approval_id"]
    paths = ("byoagent", "agents")
    out = _at_once(N, lambda i: client.post(f"/v1/{paths[i % 2]}/approvals/{aid}/approve", headers=auth(o)).status_code)
    assert sorted(out) == [200] + [409] * (N - 1)
    db.refresh(g)
    assert sum("Only once please" in m["content"] for m in chat.messages.get(g.zulip_channel_id, [])) == 1


def test_parallel_drafts_and_handshakes_stay_inside_the_day(client, db, make_user):
    a, b = make_user(), make_user()
    cap = service.limits_for(db, a.id)["drafts_per_day"]
    _, t = mk(client, a, ["drafts.write"])
    _run(cap + 6, lambda _db, i: call(client, t["token"], "draft_home_post", {"text": f"Update number {i}"}))
    db.expire_all()
    assert db.query(Approval).filter_by(owner_id=a.id).count() == cap
    _, token = mk_a2a(client, a, "Second")
    target, _ = mk_a2a(client, b)
    db.add(AgentSettings(user_id=b.id, ai_opt_in=True, allow_prescreen=True))
    db.commit()
    _run(cap + 6, lambda _db, i: send(client, token, target["id"], {"topics": ["x"]}))
    db.expire_all()
    assert db.query(A2ATask).count() == cap


def test_one_signed_assertion_counts_once(db):
    claims = {"exp": utcnow().timestamp() + 60, "jti": "same"}
    out = _run(N, lambda s, _i: client_auth._once(s, "https://app.example/c", claims))
    assert out.count(None) == 1 and sum(isinstance(o, Exception) for o in out) == N - 1


def test_a_refresh_token_sent_in_parallel_never_forks_the_connection(client, db, make_user, _fake_cimd):  # noqa: F811
    cid, tok, _, _ = connect(client, make_user())
    form = {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": cid}
    out = [r for r in _at_once(N, lambda _i: client.post("/v1/byoagent/oauth/token", data=form)) if r.status_code == 200]
    db.expire_all()
    live = db.query(OAuthRefresh).filter(OAuthRefresh.used_at.is_(None), OAuthRefresh.revoked_at.is_(None)).count()
    working = sum(mcp(client, r.json()["access_token"], "ping").status_code == 200 for r in out)
    assert live <= 1 and working <= 1, (live, working, len(out))


def test_parallel_installs_stay_inside_the_limit(client, db, make_user, monkeypatch):
    monkeypatch.setattr(installs, "MAX_PER_TARGET", 2)
    monkeypatch.setattr(service_ss, "expert_evidence", lambda _db, _uid: {"papers": 1, "badges": [], "verified": True})
    runner.set_runner(runner.FakeSkillRunner())
    u = make_user()
    g = groups.create_group(db, "G", u.id)
    db.commit()
    signer = register(client, u)
    versions = [publish(client, u, {**PKG, "name": f"Skill {i}"}, signer)[1] for i in range(5)]
    for v in versions:
        assert client.post(f"/v1/signedskills/versions/{v['version_id']}/publish", headers=auth(u)).status_code == 200
    out = _at_once(5, lambda i: client.post(f"/v1/signedskills/versions/{versions[i]['version_id']}/install",
                                            json={"target_kind": "group", "target_id": g.id}, headers=auth(u)).status_code)
    runner.set_runner(None)
    assert sorted(out) == [201, 201, 409, 409, 409]


def test_a_slow_message_does_not_hold_a_connection(client, db, make_user):
    """More half-sent messages than the pool has connections, and another request still gets through."""
    from agora.core.db import get_engine

    _, t = mk(client, make_user())
    gate = threading.Event()

    def body():
        yield b'{"jsonrpc": "2.0", "id": 1, '
        gate.wait(20)
        yield b'"method": "ping"}'

    headers = {"Authorization": f"Bearer {t['token']}"}
    threads = [threading.Thread(target=lambda: client.post("/v1/byoagent/mcp", content=body(), headers=headers)) for _ in range(4)]
    for th in threads:
        th.start()
    time.sleep(1.5)
    in_use = get_engine().pool.checkedout()
    gate.set()
    for th in threads:
        th.join(20)
    assert in_use <= 1  # the test's own session at most
