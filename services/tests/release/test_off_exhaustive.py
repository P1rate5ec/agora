"""Launch guarantee A: a switched-off module is refused by the server, on every path, for every caller.

Walks the app's real route table (no hand-written list), so a route added to an `off` module tomorrow is covered by
this file without anyone touching it. Also checks what the route walk cannot see: the OpenAPI document, the feature
endpoint, event handlers, periodic jobs, notifications, search types, and that export and erasure of the data an
`off` module already holds keep working (a legal duty, not a feature)."""
from __future__ import annotations

import functools
import re

import pytest
from starlette.websockets import WebSocketDisconnect

from agora.core import events, release
from tests.conftest import auth

NOT_FOUND = {"detail": "Not Found"}


def _flatten(routes, prefix: str = ""):
    for r in routes:
        ctx = getattr(r, "include_context", None)
        if ctx is not None:
            yield from _flatten(r.original_router.routes, prefix + ctx.prefix)
        else:
            yield prefix + getattr(r, "path", ""), r


@functools.lru_cache(maxsize=1)
def _table() -> tuple:
    from agora.main import create_app

    return tuple(_flatten(create_app().routes))


def _off_modules() -> list[str]:
    import json

    manifest = json.loads(release.DEFAULT_MANIFEST.read_text())["modules"]
    return sorted(n for n in release.discover_modules() if manifest.get(n, {}).get("channel", "off") == "off")


OFF = _off_modules()


def _owner(path: str, route) -> str | None:
    """The module a route belongs to: by its endpoint's code, or for anything without one (mounts, static files,
    websockets) by its path."""
    m = release.module_of(getattr(getattr(route, "endpoint", None), "__module__", "") or "")
    if m:
        return m
    seg = path.split("/v1/", 1)[1].split("/", 1)[0] if "/v1/" in path else ""
    return seg or None


def _routes(module: str) -> list[tuple[str, str, str]]:
    """(kind, method, concrete path) for every route the app mounts for `module`."""
    out = []
    for path, r in _table():
        if _owner(path, r) != module:
            continue
        concrete = re.sub(r"\{[^}]+\}", "x", path)
        kind = type(r).__name__
        if "WebSocket" in kind:
            out.append(("ws", "WS", concrete))
            continue
        methods = sorted(getattr(r, "methods", None) or {"GET"})
        out += [("http", m, concrete) for m in methods]
    return out


def test_launch_manifest_switches_off_what_core_fallback_leaves_out(launch):
    assert set(OFF) == set(release.discover_modules()) - release.CORE_FALLBACK
    assert all(not release.is_running(m) for m in OFF)


def test_every_route_in_the_app_belongs_to_a_module_or_is_a_known_core_route():
    """Nothing outside /v1/<module>/ can serve a module: the gate keys on the path."""
    core_paths = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc", "/healthz", "/readyz", "/v1/features",
                  "/v1/admin/release", "/v1/admin/health"}
    for path, r in _table():
        m = release.module_of(getattr(getattr(r, "endpoint", None), "__module__", "") or "")
        if m is None:
            assert path in core_paths, path
        else:
            assert path == f"/v1/{m}" or path.startswith(f"/v1/{m}/"), (path, m)


@pytest.mark.parametrize("module", OFF)
def test_every_route_of_an_off_module_is_404_for_anonymous_member_admin_and_tester(launch, client, make_user, module):
    """The per-IP limiter in front of the gate answers 429 alike for every path (known, gated or unknown); it is
    lifted here so the walk sees the gate's own answer on every route."""
    from agora.core import http

    async def always(*_a, **_k):
        return True

    launch.setattr(http, "allow_async", always)
    member = make_user("Member", age_checked=True)
    admin = make_user("Admin", is_admin=True, age_checked=True)
    callers = {"anonymous": {}, "member": auth(member), "admin": auth(admin, "admin"),
               "moderator": auth(admin, "moderator"), "labs tester": auth(member, "agora-labs,agora-alpha,agora-beta")}
    routes = _routes(module)
    assert routes, f"{module} mounts no routes"
    for kind, method, path in routes:
        for who, headers in callers.items():
            if kind == "ws":
                with pytest.raises(WebSocketDisconnect), client.websocket_connect(path, headers=headers):
                    pass
                continue
            for p in (path, path + "/", path + "?x=1"):
                r = client.request(method, p, headers=headers, content=b'{"x": 1}')
                body = r.json() if method != "HEAD" and r.content else NOT_FOUND
                assert (r.status_code, body) == (404, NOT_FOUND), (who, method, p, r.status_code, r.text[:200])


def test_off_modules_are_not_listed_anywhere_a_client_can_read(launch, client, make_user):
    member = make_user("Member", age_checked=True)
    for headers in ({}, auth(member), auth(member, "admin"), auth(member, "agora-labs")):
        listed = set(client.get("/v1/features", headers=headers).json()["modules"])
        assert listed.isdisjoint(OFF), listed & set(OFF)
    doc = client.get("/openapi.json")
    assert doc.status_code == 200
    spec = doc.json()
    for module in OFF:
        leaked = [p for p in spec["paths"] if p == f"/v1/{module}" or p.startswith(f"/v1/{module}/")]
        assert leaked == [], leaked
        assert module not in {t.get("name") for t in spec.get("tags", []) if isinstance(t, dict)}
        assert all(module not in op.get("tags", []) for ops in spec["paths"].values() for op in ops.values()
                   if isinstance(op, dict)), module


def test_openapi_still_lists_core_routes_and_follows_the_switch(launch, client):
    paths = client.get("/openapi.json").json()["paths"]
    assert "/v1/profile/me" in paths and "/v1/features" in paths
    assert not any(p.startswith("/v1/missingpiece/") for p in paths)
    launch.setenv("AGORA_FEATURE_MISSINGPIECE", "ga")
    assert any(p.startswith("/v1/missingpiece/") for p in client.get("/openapi.json").json()["paths"])
    launch.setenv("AGORA_FEATURE_MISSINGPIECE", "labs")  # cohort features are not advertised to the public document
    assert not any(p.startswith("/v1/missingpiece/") for p in client.get("/openapi.json").json()["paths"])


def test_openapi_components_of_off_modules_are_not_described(launch, client):
    """A schema only an off module uses (its request and response bodies) must not be in the public document."""
    spec = client.get("/openapi.json").json()
    text = str(spec)
    refs = set(re.findall(r"#/components/schemas/([\w.-]+)", text))
    assert set(spec.get("components", {}).get("schemas", {})) <= refs | {"HTTPValidationError", "ValidationError"}


# ---- background work --------------------------------------------------------------------------------------------
def test_no_off_module_handler_runs_on_a_core_event(launch):
    """Every registered subscriber of an off module is skipped, except account-lifecycle events (erasure, bans) and
    the listed protective revocations. A subscriber registered by an off module must carry that module's name."""
    seen = 0
    for event_type, handlers in list(events._handlers.items()):
        for fn in handlers:
            mod = getattr(fn, "__module__", "") or ""
            assert mod.startswith(("agora.modules.", "agora.core.")), (event_type, mod)
            m = release.module_of(fn)
            if m is None or release.is_running(m):
                continue
            seen += 1
            allowed = release.handler_allowed(event_type, fn)
            protective = f"{mod}:{getattr(fn, '__qualname__', '')}" in release.ALWAYS_HANDLERS
            assert allowed == (event_type in release.ALWAYS_EVENTS or protective), (event_type, mod)
    assert seen > 50


def test_every_periodic_job_has_an_owner_and_off_jobs_are_disabled(launch):
    """Disabled, except the listed retention jobs (they only delete what has expired)."""
    from agora.jobs import all_jobs

    jobs = all_jobs()
    assert jobs
    for job in jobs:
        m = release.job_module(job)
        if m is None:  # core plumbing only (outbox relay, side-effect drain: gated per handler inside)
            assert (getattr(job.func, "__module__", "") or "").startswith("agora.core."), job.name
            continue
        assert release.job_allowed(job) == (release.is_running(m) or job.name in release.ALWAYS_JOBS), job.name


def test_the_protective_jobs_exist(launch):
    """A renamed job must not silently fall off the list."""
    from agora.jobs import all_jobs

    assert {j.name for j in all_jobs() if j.available} >= release.ALWAYS_JOBS


def test_off_module_side_effect_kinds_are_held(launch):
    from agora.core import sideeffects

    for kind, fn in sideeffects._handlers.items():
        m = release.module_of(fn)
        assert m is not None or (getattr(fn, "__module__", "") or "").startswith("agora.core."), kind
        if m is not None:
            deletion = f"{fn.__module__}:{fn.__qualname__}" in release.ALWAYS_HANDLERS  # only deletes or closes
            assert release.callable_running(fn) == (release.is_running(m) or deletion), kind


# ---- notifications ----------------------------------------------------------------------------------------------
def test_notifications_of_an_off_module_are_not_delivered_or_listed(launch, client, db, make_user):
    from agora.core.notify import notify
    from agora.modules.notifications.models import NotificationItem, PushOutbox

    u = make_user("Member", age_checked=True)
    launch.setenv("AGORA_FEATURE_FAVORLOOPS", "ga")
    notify(db, u.id, "favorloops.cancelled", "A favor loop was cancelled", "x", {"loop_id": "l1"})  # from when it was on
    db.commit()
    launch.delenv("AGORA_FEATURE_FAVORLOOPS")
    notify(db, u.id, "favorloops.cancelled", "Another one", "x", {"loop_id": "l2"})  # an off module's lifecycle step
    notify(db, u.id, "questions.answered", "Your question has an answer", "x", {})
    db.commit()
    stored = db.query(NotificationItem).filter(NotificationItem.user_id == u.id).all()
    assert sorted(i.title for i in stored) == ["A favor loop was cancelled", "Your question has an answer"]
    assert db.query(PushOutbox).filter(PushOutbox.user_id == u.id).count() == 2  # the old one was pushed while on
    listed = client.get("/v1/notifications", headers=auth(u)).json()
    items = listed["items"] if isinstance(listed, dict) else listed
    assert [i["kind"] for i in items] == ["questions.answered"]
    assert client.get("/v1/notifications/unread-count", headers=auth(u)).json()["unread_count"] == 1
    launch.setenv("AGORA_FEATURE_FAVORLOOPS", "ga")  # switched on again: the old item is back
    listed = client.get("/v1/notifications", headers=auth(u)).json()
    items = listed["items"] if isinstance(listed, dict) else listed
    assert sorted(i["kind"] for i in items) == ["favorloops.cancelled", "questions.answered"]


def test_digest_leaves_out_notifications_of_off_modules(launch, db, make_user):
    from datetime import timedelta

    from agora.core.ids import utcnow
    from agora.modules.notifications import mail, service
    from agora.modules.notifications.models import EmailOutbox, NotificationItem

    u = make_user("Member", age_checked=True)
    service.update_prefs(db, u.id, kinds={"*": {"email_digest": True}})
    db.add(NotificationItem(user_id=u.id, kind="vault.unlocked", title="Vault thing", body="", data={},
                            created_at=utcnow() - timedelta(hours=1)))
    db.add(NotificationItem(user_id=u.id, kind="questions.answered", title="Answer", body="", data={},
                            created_at=utcnow() - timedelta(minutes=30)))
    db.flush()
    mail.send_digests(db, now=utcnow())
    rows = db.query(EmailOutbox).filter(EmailOutbox.user_id == u.id).all()
    assert len(rows) == 1 and "Vault thing" not in rows[0].text and "Answer" in rows[0].text


# ---- search -------------------------------------------------------------------------------------------------------
def test_search_types_are_served_by_running_modules_only(launch):
    from agora.modules.search import service

    owners = {"people": "profile", "groups": "groups", "posts": "feed", "questions": "questions",
              "papers": "integrations", "messages": "chat"}
    assert set(service.TYPES) == set(owners)
    assert all(release.channel(m) == "core" for m in owners.values())


# ---- data protection ----------------------------------------------------------------------------------------------
def test_export_still_includes_off_modules(launch, db, make_user):
    from agora.modules.account.service import collect_export

    u = make_user("Member", age_checked=True)
    out = collect_export(db, u.id)
    assert out["errors"] == {} and out["complete"] is True
    exported_off = [m for m in out["modules"] if m in OFF]
    assert len(exported_off) >= 20, exported_off


def test_erasure_still_reaches_every_off_module(launch, db, make_user):
    from agora.modules.account import erasure
    from agora.modules.account.models import AccountErasureStep

    u = make_user("Leaver", age_checked=True)
    er = erasure.start(db, u.id, "member")
    steps = db.query(AccountErasureStep).filter(AccountErasureStep.erasure_id == er.id,
                                                 AccountErasureStep.kind == "module").all()
    by_module = {release.module_of(s.step.split(":", 1)[0]): s.status for s in steps}
    off_steps = {m: st for m, st in by_module.items() if m in OFF}
    assert len(off_steps) >= 30
    assert set(off_steps.values()) == {"done"}, {m: st for m, st in off_steps.items() if st != "done"}


@pytest.mark.parametrize("module", OFF)
def test_data_protection_functions_of_off_modules_stay_callable(launch, db, make_user, module):
    import importlib

    from agora.core.release_gate import FeatureUnavailable

    try:
        api = importlib.import_module(f"agora.modules.{module}.api")
    except ModuleNotFoundError:
        pytest.skip("no api.py")
    u = make_user("Member", age_checked=True)
    for name in ("export_user_data", "delete_user_data", "erase_user"):
        fn = getattr(api, name, None)
        if fn is None:
            continue
        try:
            fn(db, u.id)
        except FeatureUnavailable:  # pragma: no cover - the failure this test exists for
            pytest.fail(f"{module}.api.{name} is refused while the module is off")
