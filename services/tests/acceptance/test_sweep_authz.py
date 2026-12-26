"""Systematic authorization sweep over every OpenAPI route with a path parameter.

Method: user A seeds one private object of each kind (C is A's counterpart). Then every route that has a
path parameter is called (a) unauthenticated and (b) as an unrelated user B, with ids filled from A's objects
(unknown params get a random id) and an empty JSON body. Findings:
  - any 5xx is a defect;
  - any 2xx unauthenticated is a defect (except routes listed in PUBLIC);
  - any 2xx for B whose body contains A's private marker strings is a defect unless the route is in PUBLIC.
The rate limits are off for the walk: a 429 would hide what the route itself answers.
Results are printed (run with -s); AGORA_SWEEP_OUT=<file> also writes them there.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from tests.acceptance.helpers import seed_world
from tests.conftest import auth

# Routes that are public by design (spec: proofs/keys/profiles are visible subject to field visibility).
PUBLIC_OK = {
    ("GET", "/v1/vault/keys/{user_id}"),  # public key directory
    ("GET", "/v1/profile/{user_id}"),  # visibility-filtered profile
    ("GET", "/v1/seal/{seal_id}/proof"),  # proofs are verifiable by anyone with the id
    ("POST", "/v1/seal/{seal_id}/verify"),
    ("GET", "/v1/fieldverdict/leaderboard/{field}"),  # README: public aggregate leaderboard, no auth
}
WEBHOOKS = re.compile(r"/webhooks/|/events$|/relay/")
MARKERS = ("Secret lab", "private note", "Secret idea", "Private dead end", "Need a stats person", "Secret vote", "Secret deal")

ALIASES = {"request_id": ["request_id"], "cid": [], "rid": [], "status_id": [], "source": [], "kind": [],
           "scope_type": [], "scope_id": ["group_id"], "subject_id": [], "provider": [], "helper_id": ["user_id"]}


def _fill(path: str, ids: dict[str, str]) -> str:
    def rep(m):
        name = m.group(1)
        if path.startswith("/v1/missingpiece") and name == "request_id" and "request_id_mp" in ids:
            return ids["request_id_mp"]
        for cand in [name, *ALIASES.get(name, [])]:
            if cand in ids:
                return ids[cand]
        return {"source": "orcid", "kind": "analysis", "scope_type": "group", "provider": "fake"}.get(name, "nonexistent0001")
    return re.sub(r"\{(\w+)\}", rep, path)


def test_authorization_sweep(client, make_user, monkeypatch):
    for k in [k for k in os.environ if k.startswith("AGORA_FLAG_")]:
        monkeypatch.delenv(k)
    for flag in ("ESCROW", "IPREGISTRY", "WORKSPACES", "PAYMENTS", "GOVERNANCE", "VAULT", "SEAL", "MISSINGPIECE"):
        monkeypatch.setenv(f"AGORA_FLAG_{flag}", "1")
    from agora.core import http

    async def always(*_a, **_k) -> bool:
        return True

    monkeypatch.setattr(http, "allow_async", always)
    monkeypatch.setattr(http, "check_user_rate", lambda *_a, **_k: True)
    a, b, c = make_user("Alice"), make_user("Bob"), make_user("Carol")
    ids = seed_world(client, a, c)
    spec = client.app.openapi()
    findings, rows = [], []
    for path, ops in spec["paths"].items():
        if "{" not in path:
            continue
        for method in ops:
            m = method.upper()
            url = _fill(path, ids)
            kw = {"json": {}} if m in ("POST", "PUT", "PATCH") else {}
            r_anon = client.request(m, url, **kw)
            r_b = client.request(m, url, headers=auth(b), **kw)
            row = {"method": m, "path": path, "url": url, "anon": r_anon.status_code, "unrelated": r_b.status_code}
            leak = [mk for mk in MARKERS if mk in r_b.text]
            public = (m, path) in PUBLIC_OK
            if r_anon.status_code >= 500 or r_b.status_code >= 500:
                findings.append({**row, "issue": "5xx"})
            elif r_anon.status_code < 300 and not public and not WEBHOOKS.search(path):
                findings.append({**row, "issue": "2xx unauthenticated"})
            elif r_b.status_code < 300 and leak and not public:
                findings.append({**row, "issue": f"unrelated user sees A's data: {leak}"})
            rows.append(row)
    if out := os.environ.get("AGORA_SWEEP_OUT", ""):
        Path(out).write_text(json.dumps({"seeded_ids": sorted(ids), "routes_called": len(rows), "findings": findings,
                                         "rows": rows}, indent=1))
    assert [r["path"] for r in rows if 429 in (r["anon"], r["unrelated"])] == []
    print(json.dumps({"seeded": sorted(ids), "n": len(rows), "findings": findings}, indent=1))
    known = {(f["method"], f["path"]) for f in findings}
    unexpected = known - KNOWN_DEFECTS
    assert not unexpected, f"new authorization findings: {sorted(unexpected)}"


# Findings already filed in docs/DEFECTS.md (kept visible there); new ones fail this test.
KNOWN_DEFECTS: set[tuple[str, str]] = set()

