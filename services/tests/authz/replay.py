"""Authorisation replay: a pytest plugin that turns every module suite into an access-control test.

The module suites create real objects and use them as the right person. With this plugin on, each request that
succeeded is sent again, from the same database state, as people who should not be able to do it: nobody (no
token), an unrelated member, someone else's AI agent, a plain member of the owner's groups, a member the owner blocked,
and an admin of Agora who is not in the group. The database is put back
after each try, so the suite itself does not notice.

    AGORA_AUTHZ_REPLAY=/tmp/replay.jsonl PYTHONPATH=$PWD .venv/bin/pytest -p tests.authz.replay tests/<module> -q

Each line of the output is one try; `python -m tests.authz.replay_report <file>` lists what got through. In-memory SQLite only."""
from __future__ import annotations

import copy
import json
import os
import re
import uuid

import pytest

OUT = os.environ.get("AGORA_AUTHZ_REPLAY", "")
PER_TEST_MAX = int(os.environ.get("AGORA_AUTHZ_REPLAY_PER_ROUTE", "2"))  # tries per route in one run
ID = re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")
PERSONAS = ("anon", "stranger", "agent", "groupmate", "blocked", "admin")
_seen: dict[str, int] = {}
_busy = False
_test = ""


def _dbapi():
    from agora.core import db as core_db

    return core_db.get_engine().raw_connection().driver_connection


def _bridge_state():
    from agora.core import bridge

    out = []
    for b in (bridge._chat, bridge._social):
        try:
            out.append((b, copy.deepcopy(b.__dict__)))
        except Exception:  # noqa: BLE001, S112 - a test double that cannot be copied: its state is not restored
            continue
    return out


def _put_back(raw: bytes, bridges) -> None:
    con = _dbapi()
    if con.in_transaction:
        con.rollback()
    con.deserialize(raw)
    for b, state in bridges:
        b.__dict__.clear()
        b.__dict__.update(copy.deepcopy(state))


def _people(caller: str | None) -> dict[str, str | None]:
    """Insert the personas; returns persona -> dev token (None = no token)."""
    con = _dbapi()
    out: dict[str, str | None] = {"anon": None}

    def user(name: str, **kw) -> str:
        uid = uuid.uuid4().hex
        row = {"id": uid, "display_name": f"zz-{name}", "email": f"{uid[:12]}@example.org", "zulip_user_id": f"zz{uid[:8]}",
               "mastodon_account_id": f"zm{uid[:8]}", "status": "active", "is_admin": 0, "is_agent": 0, "adult_confirmed": 1,
               "age_checked": 1, "created_at": "2026-01-01 00:00:00.000000", "updated_at": "2026-01-01 00:00:00.000000", **kw}
        con.execute(f"INSERT INTO users ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
        return uid

    stranger = user("stranger")
    out["stranger"] = f"dev:{stranger}"
    out["agent"] = "dev:" + user("agent", is_agent=1, owner_user_id=stranger)
    out["admin"] = f"dev:{user('admin')}:admin"
    if caller:
        mate, blocked = user("groupmate"), user("blocked")
        groups = [g for (g,) in con.execute("SELECT group_id FROM group_members WHERE user_id=? AND left_at IS NULL", (caller,))]
        for g in groups:
            con.execute("INSERT INTO group_members (id, group_id, user_id, role, joined_at) VALUES (?,?,?,?,?)",
                        (uuid.uuid4().hex, g, mate, "member", "2026-01-01 00:00:00.000000"))
        if groups:
            out["groupmate"] = f"dev:{mate}"
        cols = [c[1] for c in con.execute("PRAGMA table_info(moderation_blocks)")]
        if {"blocker_id", "blocked_id"} <= set(cols):
            row = {"id": uuid.uuid4().hex, "blocker_id": caller, "blocked_id": blocked}
            row.update({c: "2026-01-01 00:00:00.000000" for c in ("created_at", "updated_at") if c in cols})
            con.execute(f"INSERT INTO moderation_blocks ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
            out["blocked"] = f"dev:{blocked}"
    return out


def _caller(kwargs, client) -> str | None:
    h = {k.lower(): v for k, v in {**dict(client.headers), **dict(kwargs.get("headers") or {})}.items()}
    a = str(h.get("authorization", ""))
    return a.split(":")[1] if a.lower().startswith("bearer dev:") else None


def _with_token(kwargs, token: str | None) -> dict:
    kw = dict(kwargs)
    headers = {k: v for k, v in dict(kw.get("headers") or {}).items() if k.lower() != "authorization"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    kw["headers"] = headers
    return kw


def _rows(con) -> dict[str, set[str]]:
    return {t: {repr(r) for r in con.execute(f'SELECT * FROM "{t}"')}
            for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}


def _changes(before: bytes, con) -> dict[str, list[str]]:
    """Tables whose rows were changed or deleted, and tables that got new ones (the inserted people aside)."""
    import sqlite3

    old = sqlite3.connect(":memory:")
    old.deserialize(before)
    was, now = _rows(old), _rows(con)
    old.close()
    new = {t: [r for r in now[t] - was.get(t, set()) if "zz-" not in r] for t in now}
    return {"touched": sorted(t for t in was if was[t] - now.get(t, set())),
            "added": sorted(t for t, rows in new.items() if rows and t not in ("group_members", "moderation_blocks"))}


def _install(monkey: pytest.MonkeyPatch) -> None:
    from starlette.testclient import TestClient

    from tests.authz.routes import Matcher, table

    original = TestClient.request

    def request(self, method, url, **kwargs):
        global _busy
        if _busy or "/v1/" not in str(url) or os.environ.get("AGORA_TEST_DATABASE_URL"):
            return original(self, method, url, **kwargs)
        app = self.app
        if not hasattr(app, "routes") or not hasattr(app.state, "modules"):
            return original(self, method, url, **kwargs)
        if not hasattr(app.state, "authz_matcher"):
            app.state.authz_matcher = Matcher(table(app))
        path = str(url).split("?")[0]
        hit = app.state.authz_matcher.match(method.upper(), path if path.startswith("/") else "/" + path.split("/", 3)[-1])
        if hit is None or _seen.get(hit[0].key, 0) >= PER_TEST_MAX:
            return original(self, method, url, **kwargs)
        con = _dbapi()
        if con.in_transaction:  # the request commits on this same connection anyway (StaticPool)
            con.commit()
        before, bridges = con.serialize(), _bridge_state()
        resp = original(self, method, url, **kwargs)
        if not 200 <= resp.status_code < 300:
            return resp
        _seen[hit[0].key] = _seen.get(hit[0].key, 0) + 1
        con = _dbapi()
        if con.in_transaction:
            return resp
        after, after_bridges = con.serialize(), _bridge_state()
        _busy = True
        saved_headers = {k: v for k, v in self.headers.items() if k.lower() == "authorization"}
        for k in saved_headers:
            del self.headers[k]
        try:
            _replay(self, original, hit, method, url, kwargs, resp, before, bridges)
        finally:
            self.headers.update(saved_headers)
            _put_back(after, after_bridges)
            _busy = False
        return resp

    monkey.setattr(TestClient, "request", request)


def _worth_trying(route) -> list[str]:
    """Who is not already turned away by the route's own gate (tests/authz/test_gates.py proves those)."""
    from tests.authz.gates import HUMAN_GATES, gate

    g = gate(route)
    if g in ("admin", "moderator"):
        return []
    return [w for w in PERSONAS if not (w == "anon" and g != "public") and not (w == "agent" and g in HUMAN_GATES)]


def _replay(client, original, hit, method, url, kwargs, resp, before, bridges) -> None:
    from agora.core import http

    async def always(*_a, **_k):
        return True

    route, params = hit
    limits = (http.allow_async, http.check_user_rate)
    http.allow_async, http.check_user_rate = always, lambda *_a, **_k: True
    caller = _caller(kwargs, client)
    lines = []
    ids_out = set(ID.findall(resp.text))
    try:
        for who in _worth_trying(route):
            _put_back(before, bridges)
            tokens = _people(caller)
            if who not in tokens:
                continue
            count = _dbapi().total_changes
            row = {"route": route.key, "module": route.module, "test": _test, "who": who, "url": str(url), "caller": caller,
                   "query_or_body_ids": bool(ID.search(str(url).split("?")[-1] if "?" in str(url) else "")
                                             or ID.search(repr(kwargs.get("json"))) or ID.search(repr(kwargs.get("params"))))}
            try:
                r = original(client, method, url, **_with_token(kwargs, tokens[who]))
            except Exception as exc:  # noqa: BLE001 - TestClient re-raises server errors: that is a 500
                lines.append({**row, "status": 500, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
                continue
            row |= {"status": r.status_code, "same": r.content == resp.content, "body": r.text[:1500],
                    "shared_ids": len(ids_out & set(ID.findall(r.text)))}
            con = _dbapi()
            if con.in_transaction:
                con.rollback()
            if r.status_code < 300:
                row |= _changes(before, con) if con.total_changes != count else {"touched": [], "added": []}
            elif who == "stranger" and any(ID.fullmatch(p) for p in params):
                # Same request for an object that does not exist: a different answer tells the caller that this one does.
                ghost = str(url)
                for p in params:
                    if ID.fullmatch(p):
                        ghost = ghost.replace(p, uuid.uuid4().hex)
                _put_back(before, bridges)
                token = _people(caller)[who]
                try:
                    g = original(client, method, ghost, **_with_token(kwargs, token))
                    row |= {"ghost": g.status_code, "ghost_body": g.text[:300]}
                except Exception as exc:  # noqa: BLE001
                    row["ghost"] = f"500 {type(exc).__name__}"
            lines.append(row)
    finally:
        http.allow_async, http.check_user_rate = limits
        with open(OUT, "a", encoding="utf-8") as f:
            f.writelines(json.dumps(line) + "\n" for line in lines)


def pytest_collection_modifyitems(items) -> None:
    if OUT:  # a test that never calls the API has nothing to repeat
        items[:] = [i for i in items if any("client" in f for f in getattr(i, "fixturenames", ()))]


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item) -> None:
    global _test
    _test = item.nodeid


@pytest.fixture(autouse=True, scope="session")
def _authz_replay():
    mp = pytest.MonkeyPatch()
    if OUT:
        _install(mp)
    yield
    mp.undo()
