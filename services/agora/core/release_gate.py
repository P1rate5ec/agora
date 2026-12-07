"""Server-side enforcement of the release registry (agora.core.release): third-pass audit N3, Kimi Phase 0 exit gate.

1. `ReleaseGateMiddleware` (pure ASGI, innermost, before routing, body parsing and validation): a request to
   `/v1/<module>/...` of a module the caller may not use is answered **404 {"detail": "Not Found"}**, byte for byte
   what FastAPI answers for a route that does not exist. Why 404 and not 403: a crafted request learns nothing
   (not even that the feature exists or which cohort would open it), clients already treat 404 as "absent", and a
   403 would invite retries with other credentials. The middleware runs before validation, so malformed bodies
   get the same 404. Clients learn what they may use from `GET /v1/features`, never by probing.
2. `guard_api(module)`: the public functions of an `off` module's `api.py` raise `FeatureUnavailable`
   (403, `{"code": "feature_unavailable", "feature": m}`) when another module calls them. The calling feature is
   already known to the caller, so naming the missing dependency is safe and lets the UI explain it. Export,
   deletion, erasure and revocation functions stay callable (data protection).
3. Event handlers, periodic jobs and side effects of `off` modules are skipped in `core.events`, `agora.worker`
   and `core.sideeffects` (they call `release.handler_allowed` / `job_allowed` / `callable_running`).
"""
from __future__ import annotations

import functools
import importlib
import inspect
import json
import logging
from typing import Any

from fastapi import HTTPException

from . import release

log = logging.getLogger("agora.release")

NOT_FOUND_BODY = json.dumps({"detail": "Not Found"}).encode()
_GUARDED = "__agora_release_guarded__"


class FeatureUnavailable(HTTPException):
    def __init__(self, module: str):
        super().__init__(status_code=403, detail={"code": "feature_unavailable", "feature": module})
        self.module = module


def module_for_path(path: str) -> str | None:
    """`/v1/<module>/...` (tolerating a proxy root path before /v1) -> module name, if it is a module."""
    idx = path.find("/v1/")
    if idx < 0:
        return None
    seg = path[idx + 4:].split("/", 1)[0]
    return seg if seg in release.state().modules else None


def _principal_for(scope: dict[str, Any]) -> Any | None:
    """Resolve the caller like `get_principal` (same token rules, same database), or None when it would fail."""
    from starlette.requests import Request

    from .auth import _principal
    from .db import get_db

    headers = dict(scope.get("headers") or [])
    authorization = headers.get(b"authorization", b"").decode("latin-1") or None
    if not authorization:
        return None
    app = scope.get("app")
    dep = getattr(app, "dependency_overrides", {}).get(get_db, get_db)
    gen = dep()
    db = next(gen)
    principal = None
    try:
        principal = _principal(authorization, db, allow_banned=False, request=Request(scope))
    except Exception:  # noqa: BLE001 - any failure to identify the caller denies (fail closed)
        principal = None
    finally:
        try:
            next(gen)  # commit (a first-seen user row) and close
        except StopIteration:
            pass
    return principal


class ReleaseGateMiddleware:
    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        module = module_for_path(scope.get("path", ""))
        if module is None or release.channel(module) in ("core", "ga"):
            await self.app(scope, receive, send)
            return
        allowed = False
        if release.channel(module) != "off":
            from starlette.concurrency import run_in_threadpool

            principal = await run_in_threadpool(_principal_for, scope)
            allowed = release.may_use(module, principal)
        if allowed:
            await self.app(scope, receive, send)
            return
        if _bearer(scope):  # a decoy credential tried on a switched-off feature still trips the alarm
            from starlette.concurrency import run_in_threadpool

            await run_in_threadpool(_tripwire, scope)
        await _deny(scope, send)


def _bearer(scope: dict[str, Any]) -> str:
    raw = dict(scope.get("headers") or []).get(b"authorization", b"").decode("latin-1")
    return raw.split(" ", 1)[1].strip() if raw.lower().startswith("bearer ") else ""


def _tripwire(scope: dict[str, Any]) -> None:
    """Run the honeytoken check (core.auth._tripwire: no-op unless the token is shaped like a decoy)."""
    from starlette.requests import Request

    from .auth import _tripwire as check

    try:
        check(_bearer(scope), Request(scope))
    except Exception:
        log.exception("tripwire check on a gated route failed")


async def _deny(scope: dict[str, Any], send: Any) -> None:
    if scope["type"] == "websocket":
        await send({"type": "websocket.close", "code": 1008})
        return
    await send({"type": "http.response.start", "status": 404,
                "headers": [(b"content-type", b"application/json"),
                            (b"content-length", str(len(NOT_FOUND_BODY)).encode())]})
    await send({"type": "http.response.body", "body": NOT_FOUND_BODY})


# ---- api.py guard -----------------------------------------------------------------------------------------------
def _exempt(name: str) -> bool:
    return name.startswith(release.ALWAYS_API_PREFIXES)


def _wrap(module: str, fn: Any) -> Any:
    @functools.wraps(fn)
    def gated(*args: Any, **kwargs: Any) -> Any:
        if not release.is_running(module):
            raise FeatureUnavailable(module)
        return fn(*args, **kwargs)

    setattr(gated, _GUARDED, True)
    return gated


def guard_api(module: str) -> int:
    """Wrap the public functions of `agora.modules.<module>.api` (non-core modules only). Idempotent. Returns how
    many functions are guarded. Callers that look the function up at call time (`api.fn(...)`, the convention)
    get the guarded version."""
    try:
        api = importlib.import_module(f"agora.modules.{module}.api")
    except ModuleNotFoundError:
        return 0
    n = 0
    # Periodic job functions stay as they are: jobs are gated by the worker (release.job_allowed), and agora.jobs
    # holds these very objects.
    job_fns = {id(e[1]) for e in getattr(api, "PERIODIC_JOBS", None) or [] if isinstance(e, tuple | list) and len(e) == 3}
    for name, obj in list(vars(api).items()):
        if id(obj) in job_fns:
            continue
        if name.startswith("_") or not inspect.isfunction(obj) or _exempt(name):
            continue
        if release.module_of(obj) != module:  # imported helpers (sqlalchemy's select, core functions) stay as they are
            continue
        if getattr(obj, _GUARDED, False):
            n += 1
            continue
        setattr(api, name, _wrap(module, obj))
        n += 1
    return n


def guard_all(loaded: list[str]) -> None:
    st = release.state()
    for m in loaded:
        mr = st.modules.get(m)
        if mr is not None and mr.declared != "core":
            try:
                guard_api(m)
            except Exception:
                log.exception("could not guard %s.api", m)
