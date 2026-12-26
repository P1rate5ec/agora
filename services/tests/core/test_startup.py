"""Starting up and finding a route must not get slower with every module: routers are skipped on their prefix, an `off`
module's routes are not loaded in production, and whatever has to run without routes is registered without them."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from starlette.routing import Match

from agora.core import release, routing

_REGISTRIES = """
import json, sys
import agora.main as m
if sys.argv[1] == "api":
    m.create_app()
else:
    m.load_modules()
from agora.core import events, sideeffects
from agora.core.db import Base
from agora.jobs import all_jobs
print("RESULT" + json.dumps({
    "tables": sorted(Base.metadata.tables), "jobs": sorted(j.name for j in all_jobs() if j.available),
    "handlers": sorted(f"{k}:{events.handler_name(f)}" for k, fs in events._handlers.items() for f in fs),
    "side_effects": sorted(sideeffects.registered_kinds()), "isolated": sorted(sideeffects._isolated),
    "durable": sorted(events._durable), "specs": sorted(events._specs),
    "routers": sum(1 for x in sys.modules if x.startswith("agora.modules.") and x.endswith(".router"))}))
"""


def _registries(how: str) -> dict:
    out = subprocess.run([sys.executable, "-c", _REGISTRIES, how], capture_output=True, text=True, timeout=120, check=True,
                         env={**os.environ, "AGORA_ENV": "test", "PYTHONPATH": os.pathsep.join(sys.path)})
    line = next(x for x in out.stdout.splitlines() if x.startswith("RESULT"))
    return json.loads(line[len("RESULT"):])


def test_the_worker_registers_the_same_things_without_loading_routes():
    api, worker = _registries("api"), _registries("worker")
    assert api.pop("routers") > 50
    assert worker.pop("routers") < 10
    assert worker == api


def _included(app) -> list:
    return [r for r in app.router.routes if getattr(r, "original_router", None) is not None]


def test_every_router_is_narrowed_and_every_route_is_still_found(client):
    routers = _included(client.app)
    assert len(routers) > 70
    for r in routers:
        assert getattr(r, routing.NARROWED), "a router without a prefix is tried on every call"
        for ctx in r.effective_route_contexts():
            path = ctx.path_format
            for name in ctx.param_convertors:
                path = path.replace("{" + name + "}", "x1").replace("{" + name + ":path}", "x1")
            scope = {"type": "http", "path": path, "method": min(ctx.methods), "headers": []}
            assert r.matches(scope)[0] == Match.FULL, path


def test_a_call_asks_only_its_own_module(client, monkeypatch):
    asked = []
    for r in _included(client.app):
        inner = r.original_router
        real = inner.matches
        monkeypatch.setattr(inner, "matches", lambda scope, real=real, p=inner.prefix: (asked.append(p), real(scope))[1])
    assert client.get("/v1/requests/incoming").status_code == 401
    assert set(asked) == {"/requests"}
    asked.clear()
    assert client.get("/v1/no-such-module/x").status_code == 404
    assert asked == []


def test_production_loads_no_routes_of_switched_off_modules(monkeypatch):
    from agora import main

    monkeypatch.setattr(release, "is_running", lambda name: name != "vault")
    assert main._routes_wanted("vault")  # tests and local work keep every route
    monkeypatch.setattr(main, "get_settings", lambda: type("S", (), {"is_production": True})())
    assert not main._routes_wanted("vault")
    assert main._routes_wanted("requests")


def test_release_state_follows_the_environment_and_is_not_rebuilt(monkeypatch):
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "launch")
    assert not release.is_running("vault")
    built = []
    real = release._build
    monkeypatch.setattr(release, "_build", lambda: (built.append(1), real())[1])
    monkeypatch.setattr(release, "_env_key", lambda: pytest.fail("read the whole environment again"))
    for _ in range(50):
        release.is_running("vault")
    monkeypatch.undo()
    assert not built
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "launch")
    monkeypatch.setenv("AGORA_FEATURE_VAULT", "ga")
    monkeypatch.setenv("AGORA_FEATURE_SEAL", "ga")
    assert release.is_running("vault")
    monkeypatch.delenv("AGORA_FEATURE_VAULT")
    assert not release.is_running("vault")
