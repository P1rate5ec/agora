from __future__ import annotations

from agora.modules.passport import api
from tests.conftest import auth

V = "/v1/passport"


def mkagent(client, owner, name="Scout", scopes=()):
    a = client.post("/v1/byoagent/agents", json={"name": name}, headers=auth(owner)).json()
    if scopes:
        client.post(f"/v1/byoagent/agents/{a['id']}/tokens", json={"scopes": list(scopes)}, headers=auth(owner))
    return a


def allow(client, owner, agent, tx=1000, day=2000, month=5000, purposes=("data",), cps=None, currency="USD", enabled=True):
    return client.put(f"{V}/agents/{agent['id']}/allowance", headers=auth(owner),
                      json={"per_tx_minor": tx, "per_day_minor": day, "per_month_minor": month, "purposes": list(purposes),
                            "counterparties": cps, "currency": currency, "enabled": enabled})


def spend(db, a, amount, purpose="data", cp="cp1", **kw):
    out = api.authorize_spend(db, a["id"], amount, purpose, cp, **kw)
    db.commit()
    return out


def decide(client, owner, approval_id, what="approve"):
    return client.post(f"{V}/approvals/{approval_id}/{what}", headers=auth(owner))


def block(db, a, b):
    from agora.modules.moderation.models import Block

    db.add(Block(blocker_id=a.id, blocked_id=b.id))
    db.commit()
