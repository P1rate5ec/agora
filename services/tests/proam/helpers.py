from __future__ import annotations

from datetime import timedelta
from typing import Any

from agora.core.ids import utcnow
from tests.conftest import auth

FMT = {"fields": {"magnitude": {"type": "number", "min": 0, "max": 20}, "region": {"type": "string"}}}
DATA = {"metadata": {"magnitude": 9.5, "region": "CA-ON"}}


def profile(client, u, **kw) -> dict:
    body = {"skills": ["photometry"], "equipment": [{"kind": "telescope"}], "region": "CA-ON", **kw}
    r = client.put("/v1/proam/profile", json=body, headers=auth(u))
    assert r.status_code == 200, r.text
    return r.json()


def body(**kw: Any) -> dict:
    return {"title": "Variable star campaign", "kind": "observation", "specs": "Measure V magnitude nightly for two weeks.",
            "data_format": FMT, "required_equipment": ["telescope"],
            "deadline": (utcnow() + timedelta(days=10)).isoformat(), **kw}


def post(client, path: str, u, json: dict | None = None):
    return client.post(f"/v1/proam{path}", json=json or {}, headers=auth(u))


def get(client, path: str, u):
    return client.get(f"/v1/proam{path}", headers=auth(u))


def new_request(client, u, **kw) -> str:
    r = post(client, "/requests", u, body(**kw))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def offer(client, rid: str, hob) -> str:
    r = post(client, f"/requests/{rid}/claim", hob)
    assert r.status_code == 201, r.text
    return r.json()["claim_id"]


def assigned(client, sci, hob, **kw) -> tuple[str, str]:
    profile(client, hob)
    rid = new_request(client, sci, **kw)
    cid = offer(client, rid, hob)
    r = post(client, f"/claims/{cid}/decide", sci, {"accept": True})
    assert r.status_code == 200, r.text
    return rid, cid


def send(client, cid: str, hob, **kw) -> str:
    r = post(client, f"/claims/{cid}/submissions", hob, {**DATA, **kw})
    assert r.status_code == 201, r.text
    return r.json()["submission_id"]
