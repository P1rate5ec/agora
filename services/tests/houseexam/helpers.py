"""Shared set-up for the House Exam tests."""
from __future__ import annotations

from contextlib import contextmanager

import httpx

from agora.core.groups import create_group
from agora.modules.houseexam import outbound, service
from tests.conftest import auth

E = "/v1/houseexam/exams"
PUBLIC_IP = "93.184.216.34"


def setup(db, make_user, client, providers=("fake", "builtin:standard"), ai_policy="read"):
    """(admin, member, outsider, group, exam)"""
    a, b, out = make_user("A"), make_user("B"), make_user("Out")
    g = create_group(db, "Lab", a.id, [b.id], ai_policy=ai_policy)
    db.commit()
    r = client.post(E, json={"group_id": g.id, "title": "Our exam", "approved_providers": list(providers)}, headers=auth(a))
    assert r.status_code == 200, r.text
    return a, b, out, g, r.json()


def add_items(client, eid, user, n=1, kind="numeric"):
    out = []
    for i in range(n):
        r = client.post(f"{E}/{eid}/items", json={"question": f"What is {i}+{i}?", "reference": str(2 * i), "kind": kind},
                        headers=auth(user))
        assert r.status_code == 200, r.text
        r = client.post(f"{E}/{eid}/items/{r.json()['id']}/review", json={"approve": True}, headers=auth(user))
        assert r.status_code == 200, r.text
        out.append(r.json()["id"])
    return out


def start(client, eid, user, provider="fake", **more):
    return client.post(f"{E}/{eid}/runs", json={"provider": provider, "consent_providers": [provider], **more}, headers=auth(user))


def opt_in(db, user):
    from agora.modules.agents.runtime import get_settings_row

    get_settings_row(db, user.id).ai_opt_in = True
    db.commit()


@contextmanager
def override(provider, runner):
    service.set_runner_override(provider, runner)
    try:
        yield runner
    finally:
        service.set_runner_override(provider, None)


@contextmanager
def judge(fn):
    service._judge_override.append(fn)
    try:
        yield
    finally:
        service._judge_override.clear()


@contextmanager
def network(handler, ips=(PUBLIC_IP,)):
    """A pretend internet: every name resolves to `ips`, every request goes to `handler`."""
    outbound.set_transport(httpx.MockTransport(handler))
    outbound.set_resolver(lambda host, port: list(ips))
    try:
        yield
    finally:
        outbound.set_transport(None)
        outbound.set_resolver(None)
