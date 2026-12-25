"""Nothing is kept for ever, and a deleted member leaves nothing personal behind."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from agora.core.events import publish
from agora.core.ids import utcnow
from agora.core.models import User
from agora.modules.byoagent import api, retention
from agora.modules.byoagent.models import (
    A2ATask,
    AgentGroupGrant,
    ByoAgent,
    ByoAudit,
    ByoToken,
    OAuthAssertion,
    OAuthClient,
    OAuthGrant,
    OAuthRefresh,
    OAuthRequest,
)
from tests.byoagent.test_byoagent import mk
from tests.byoagent.test_oauth import authorize, connect, mcp, pkce, register


def count(db, model):
    db.expire_all()
    return db.execute(select(func.count(model.id))).scalar_one()


def test_the_job_is_registered():
    assert ("byoagent.purge_expired", retention.purge_expired, 86400) in api.PERIODIC_JOBS


def test_purge_keeps_what_is_live(client, make_user, db):
    owner = make_user()
    _, tok, _, _ = connect(client, owner)
    before = {m: count(db, m) for m in (OAuthClient, OAuthGrant, OAuthRefresh, OAuthRequest, ByoToken, ByoAgent, ByoAudit)}
    api.purge_expired(db)
    db.commit()
    assert before == {m: count(db, m) for m in before}
    assert mcp(client, tok["access_token"], "ping").status_code == 200
    api.purge_expired(db, utcnow() + timedelta(days=8))  # signed in a week ago, refresh token still good
    db.commit()
    assert count(db, OAuthGrant) == 1 and count(db, OAuthRequest) == 0 and count(db, ByoAgent) == 1 and count(db, OAuthClient) == 1


def test_purge_removes_what_lapsed(client, make_user, db):
    owner = make_user()
    a, _ = mk(client, owner)
    cid, _, _, _ = connect(client, owner)
    authorize(client, register(client, name="Never used"), pkce()[1])
    db.add(OAuthAssertion(jti_hash="x", expires_at=utcnow()))
    db.add(A2ATask(initiator_agent_id=a["id"], target_agent_id="t", turns=[], max_turns=4))
    db.add(AgentGroupGrant(agent_id=a["id"], owner_id=owner.id, group_id="g", scopes=["read"], granted_by=owner.id, revoked_at=utcnow()))
    db.commit()
    api.purge_expired(db, utcnow() + timedelta(days=9))
    db.commit()
    names = set(db.execute(select(OAuthClient.client_name)).scalars())
    assert names == {"Claude"} and count(db, OAuthAssertion) == 0
    assert db.execute(select(A2ATask.state)).scalar_one() == "canceled"
    api.purge_expired(db, utcnow() + timedelta(days=100))
    db.commit()
    assert count(db, ByoAudit) <= 3 and count(db, A2ATask) == 0 and count(db, AgentGroupGrant) == 0  # what is left was written by this run
    assert cid


def test_audit_period_is_configurable_but_never_below_billing_needs(monkeypatch):
    assert retention.audit_days() == 90
    for value, days in (("365", 365), ("1", 31), ("x", 90)):
        monkeypatch.setenv("AGORA_BYOAGENT_AUDIT_DAYS", value)
        assert retention.audit_days() == days


def test_deleting_an_account_erases_its_ai_data_and_nobody_elses(client, make_user, db):
    gone, other = make_user(), make_user()
    a, _ = mk(client, gone, name="Private lab helper")
    connect(client, gone)
    b, _ = mk(client, other)
    connect(client, other)
    db.add(A2ATask(initiator_agent_id=b["id"], target_agent_id=a["id"], turns=[{"agent_id": a["id"], "data": {"topics": ["secret"]}}], max_turns=4))
    db.commit()
    publish(db, "user.deleted", {"user_id": gone.id})
    db.commit()
    db.expire_all()
    for model in (OAuthGrant, OAuthRefresh, OAuthRequest, ByoToken, ByoAudit, AgentGroupGrant):
        assert db.query(model).filter_by(owner_id=gone.id).count() == 0, model
        if model is not AgentGroupGrant:
            assert db.query(model).filter_by(owner_id=other.id).count() > 0, model
    assert db.query(A2ATask).count() == 0
    rows = db.query(ByoAgent).filter_by(owner_id=gone.id).all()
    assert rows and all(r.status == "revoked" and r.name == retention.ERASED_NAME and not r.description for r in rows)
    assert all(db.get(User, r.user_id).display_name == retention.ERASED_NAME for r in rows)


def test_export_covers_connections_and_handshakes(client, make_user, db):
    owner = make_user()
    connect(client, owner)
    out = api.export_user_data(db, owner.id)
    assert out["connected_apps"][0]["app"] == "Claude" and out["handshakes"] == []
