"""Small helpers for the Neutral Ground tests: two groups, a room over HTTP, files and programs."""
from __future__ import annotations

import hashlib
from types import SimpleNamespace

from agora.core.groups import add_member, create_group
from tests.conftest import auth

B = "/v1/neutralground"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def two_groups(db, make_user) -> SimpleNamespace:
    w = SimpleNamespace(**{n: make_user(n) for n in ("a", "a2", "am", "b", "b2", "bm", "out")})
    w.ga = create_group(db, "Lab A", w.a.id, [w.a2.id, w.am.id])
    w.gb = create_group(db, "Lab B", w.b.id, [w.b2.id, w.bm.id])
    for g, u in ((w.ga, w.a2), (w.gb, w.b2)):
        make_admin(db, g.id, u.id)
    db.commit()
    return w


def make_admin(db, group_id: str, user_id: str) -> None:
    from agora.core.groups import membership

    m = membership(db, group_id, user_id) or add_member(db, group_id, user_id)
    m.role = "admin"
    db.flush()


class Http:
    """`h.post(user, path, body)`: calls under /v1/neutralground; `ok` raises on anything but 200."""

    def __init__(self, client) -> None:
        self.c = client

    def call(self, method: str, user, path: str, body=None, **kw):
        if body is not None:
            kw["json"] = body
        return self.c.request(method, B + path, headers=auth(user), **kw)

    def ok(self, user, path: str, body=None, method: str = "POST", **kw):
        r = self.call(method, user, path, body, **kw)
        assert r.status_code == 200, f"{method} {path}: {r.status_code} {r.text}"
        return r.json()

    def get(self, user, path: str):
        return self.ok(user, path, method="GET")

    def code(self, user, path: str, body=None, method: str = "POST", **kw) -> int:
        return self.call(method, user, path, body, **kw).status_code

    def room(self, w, **body) -> str:
        sid = self.ok(w.a, "/sessions", {"group_a_id": w.ga.id, "group_b_id": w.gb.id, "purpose": "compare", **body})[
            "session_id"]
        assert self.ok(w.b, f"/sessions/{sid}/accept")["status"] == "open"
        return sid

    def bring(self, user, group, sid: str, name: str, data: bytes, **item) -> dict:
        self.ok(user, f"/sessions/{sid}/manifest", {"group_id": group.id, "items": [
            {"name": name, "sha256": sha(data), **item}]})
        return self.ok(user, f"/sessions/{sid}/inputs", params={"group_id": group.id, "name": name}, content=data)

    def propose(self, user, sid: str, **body) -> dict:
        return self.ok(user, f"/sessions/{sid}/runs", {"program": "print(1)", "output_files": ["sum.txt"], **body})

    def runs(self, user, sid: str) -> list[dict]:
        return self.get(user, f"/sessions/{sid}/runs")
