"""Every switchable module on its own: with only the launch core, it and what it requires, its routes answer; switched
off again they are 404 like an unknown address and its data is still there when it comes back."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    func,
    select,
)

from agora.core import release
from agora.ops import feature_facts
from tests.conftest import auth
from tests.release.test_off_exhaustive import NOT_FOUND, OFF, _routes
from tests.release.timetravel import with_requires


@pytest.fixture
def unlimited(monkeypatch):
    from agora.core import http

    async def always(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(http, "allow_async", always)
    monkeypatch.setenv("AGORA_USER_RATE_LIMIT_PER_MINUTE", "0")


def switch_on(env, module: str) -> None:
    if any(release.manifest_entry(m).get("money") for m in with_requires(module)):
        env.setenv("AGORA_PAYMENTS_ACTIVATED", "1")
    for m in with_requires(module):
        env.setenv(f"AGORA_FEATURE_{m.upper()}", "ga")
        if flag := release.manifest_entry(m).get("flag"):
            env.setenv(flag, "1")
    assert release.is_running(module), release.state().modules[module].reason


def _value(col: Any) -> Any:
    t = col.type
    for kinds, v in (((DateTime,), datetime(2026, 1, 1, tzinfo=UTC)), ((Date,), datetime(2026, 1, 1, tzinfo=UTC).date()),
                     ((Boolean,), False), ((Integer, Float, Numeric), 1), ((LargeBinary,), b"x"), ((String, Text), "seed")):
        if isinstance(t, kinds):
            return v
    return {}


def _seed(db, module: str) -> dict[str, int]:
    """One row in every table of the module that takes a plain one; the counts afterwards."""
    from sqlalchemy.exc import SQLAlchemyError

    from agora.core.db import Base

    mine = set(feature_facts.tables(module))
    for table in [t for t in Base.metadata.sorted_tables if t in mine]:
        row = {c.name: _value(c) for c in table.columns if c.primary_key or c.foreign_keys
               or (not c.nullable and c.default is None and c.server_default is None)}
        try:
            with db.begin_nested():
                db.execute(table.insert().values(**row))
        except SQLAlchemyError:  # a table with rules of its own; the others stand for it
            continue
    db.commit()
    return _count(db, module)


def _count(db, module: str) -> dict[str, int]:
    out = {t.name: db.scalar(select(func.count()).select_from(t)) for t in feature_facts.tables(module)}
    db.commit()
    return out


def _walk(client, module: str, headers: dict[str, str]) -> dict[tuple[str, str], tuple[int, Any]]:
    out = {}
    for kind, method, path in _routes(module):
        if kind == "http" and method != "HEAD":
            r = client.request(method, path, headers=headers, content=b"{}" if method not in ("GET", "DELETE") else None)
            body = r.json() if r.headers.get("content-type", "").startswith("application/json") and r.content else r.text[:80]
            out[(method, path)] = (r.status_code, body)
    return out


@pytest.mark.parametrize("module", OFF)
def test_on_alone_then_off_then_on(launch, unlimited, db, make_user, module):
    from fastapi.testclient import TestClient

    from agora.main import create_app

    staff = make_user("Staff", is_admin=True, age_checked=True)
    headers = auth(staff, "admin")
    with TestClient(create_app(), raise_server_exceptions=False) as client:
        switch_on(launch, module)
        seen = _walk(client, module, headers)
        assert module in client.get("/v1/features").json()["modules"]
        crashed = {k: v for k, v in seen.items() if v[0] == 500}
        assert crashed == {}
        hidden = [k for k, v in seen.items() if v == (404, NOT_FOUND)]
        assert hidden == [], "these still answer as if the module did not exist"
        # Something a member can open without knowing an id works.
        assert any(s in (200, 201) for (m, p), (s, _) in seen.items() if m == "GET" and "/x" not in p), seen
        db.expire_all()
        before = _seed(db, module)
        assert not before or sum(before.values()) > 0

        launch.setenv(f"AGORA_FEATURE_{module.upper()}", "off")
        assert {v for v in ((s, str(b)) for s, b in _walk(client, module, headers).values())} == {(404, str(NOT_FOUND))}
        assert module not in client.get("/v1/features", headers=headers).json()["modules"]
        assert _count(db, module) == before

        launch.setenv(f"AGORA_FEATURE_{module.upper()}", "ga")
        assert _count(db, module) == before
        method, path = next((m, p) for (m, p), (s, _) in seen.items() if m == "GET" and s == 200)
        assert client.request(method, path, headers=headers).status_code != 404


@pytest.mark.parametrize("module", [m for m in OFF if release.manifest_entry(m).get("flag")])
def test_the_main_switch_in_the_manifest_is_the_real_one(launch, unlimited, client, make_user, module):
    """`flag` in the manifest: with the module on and this switch off, nothing answers; so preflight must insist on it."""
    flag = release.manifest_entry(module)["flag"]
    switch_on(launch, module)
    launch.setenv(flag, "0")
    headers = auth(make_user("Staff", is_admin=True, age_checked=True), "admin")
    assert {s for s, _ in _walk(client, module, headers).values()} == {404}
    assert flag in feature_facts.flags(module)
