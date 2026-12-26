"""App factory. Every package under agora.modules is discovered automatically:

- `models.py`   is imported so its tables are registered
- `handlers.py` is imported so its event subscriptions are registered
- `router.py`   must expose `router` (an APIRouter with its own prefix and tags); it is mounted under /v1
"""
from __future__ import annotations

import importlib
import logging
import os
import pkgutil
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

import agora.modules
from agora.core import groups as _core_groups  # noqa: F401  (registers the chat side-effect handlers)
from agora.core import models as _core_models  # noqa: F401
from agora.core.config import get_settings
from agora.core.db import init_db

log = logging.getLogger("agora")


def discover_modules() -> list[str]:
    return sorted(m.name for m in pkgutil.iter_modules(agora.modules.__path__) if m.ispkg)


def _try_import(name: str):
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name == name:
            return None
        raise


FAILED_MODULES: dict[str, str] = {}


def load_modules(app: FastAPI | None = None) -> list[str]:
    """Import every module. A module that fails to import is logged and skipped (recorded in FAILED_MODULES,
    shown by /healthz and failing /readyz) so one half-written module cannot take the whole app down.
    Set AGORA_STRICT_MODULES=1 to raise instead. In production strict loading is mandatory (a failed import crashes
    startup rather than silently running without, say, moderation)."""
    strict = os.environ.get("AGORA_STRICT_MODULES") == "1" or get_settings().is_production
    loaded = []
    for mod in discover_modules():
        base = f"agora.modules.{mod}"
        try:
            _try_import(f"{base}.models")
            _try_import(f"{base}.handlers")
            router_mod = _try_import(f"{base}.router")
        except Exception as exc:
            if strict:
                raise
            FAILED_MODULES[mod] = f"{type(exc).__name__}: {str(exc)[:200]}"
            log.error("module %s failed to import and is disabled: %s", mod, FAILED_MODULES[mod])
            continue
        FAILED_MODULES.pop(mod, None)
        if app is not None and router_mod is not None and hasattr(router_mod, "router"):
            app.include_router(router_mod.router, prefix="/v1")
        loaded.append(mod)
    from agora.core.release_gate import guard_all

    guard_all(loaded)  # calls into an `off` module's api.py raise FeatureUnavailable (third-pass N3)
    return loaded


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not init_db():
        log.info("schema is managed by Alembic (create_all off; AGORA_DB_CREATE_ALL=1 enables it for local dev)")
    chat_safety_gate("api")
    build_routes(app)
    from agora.core.metrics import Flusher

    flusher = Flusher()
    flusher.start()
    yield
    flusher.stop()


def build_routes(app: FastAPI) -> None:
    """FastAPI builds the route tables of included routers on the first request: seconds of work for all modules, on the
    event loop, while the first member (and the health check) waits. Done here instead, before the app takes requests."""
    from fastapi.routing import iter_route_contexts

    for _ in iter_route_contexts(app.routes):
        pass


def chat_safety_gate(role: str) -> None:
    """Audit C3: apply and check the chat engine's realm safety settings; in production an open realm stops startup.
    No-op with the in-memory chat fake or when the bridge module is absent."""
    try:
        from agora.modules.bridge import realm_policy
    except ModuleNotFoundError:
        return
    realm_policy.startup_gate(role)


def create_app() -> FastAPI:
    settings = get_settings()
    from agora.core import modulekeys, release
    from agora.core.auth import dev_auth_problems

    problems = settings.problems() + dev_auth_problems(settings)
    if settings.is_production:  # fail closed: no manifest, an unknown module or channel, or "all" stops startup
        problems += release.problems() + modulekeys.problems()
    for p in release.state().warnings + (() if settings.is_production else release.state().problems):
        log.warning("release: %s", p)
    if problems:  # e.g. dev_auth or the default webhook secret in production: refuse to start
        raise RuntimeError("unsafe settings: " + "; ".join(problems))
    docs = settings.docs_enabled
    from agora.core.saving import save_before_answer

    app = FastAPI(title="Agora API", version="0.1.0", lifespan=lifespan, dependencies=[save_before_answer],
                  docs_url="/docs" if docs else None,
                  redoc_url="/redoc" if docs else None, openapi_url="/openapi.json" if docs else None)
    app.state.modules = load_modules(app)
    from agora.core.http import install_middleware
    from agora.core.release_gate import ReleaseGateMiddleware
    from agora.core.release_routes import router as release_router

    app.include_router(release_router)
    # Added before the hardening middleware, so it sits inside it: a denied request gets the same headers, rate
    # limits and access log line as any other 404 (indistinguishable from a route that does not exist).
    app.add_middleware(ReleaseGateMiddleware)
    install_middleware(app, settings)
    _install_engine_busy_handler(app)
    _install_llm_error_handler(app)
    _install_validation_handler(app)
    _install_release_openapi(app)

    @app.get("/healthz", tags=["meta"])
    def healthz():
        return {"status": "ok"}  # public: no environment or module details (see /v1/admin/health)

    from agora.core.auth import Principal, require_admin

    @app.get("/v1/admin/health", tags=["meta"])
    def admin_health(_: Principal = Depends(require_admin)):
        from agora.core import release

        return {"status": "ok", "env": get_settings().env, "modules": app.state.modules, "failed_modules": FAILED_MODULES,
                "enabled_modules": sorted(n for n in app.state.modules if release.is_running(n))}

    @app.get("/readyz", tags=["meta"])
    def readyz():
        from fastapi.responses import JSONResponse
        from sqlalchemy import text

        from agora.core.db import get_engine

        checks: dict[str, str] = {}
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception as exc:  # noqa: BLE001
            checks["database"] = f"error: {type(exc).__name__}"
        checks["modules"] = "ok" if not FAILED_MODULES else "failed"  # names stay in the logs and /v1/admin/health
        ready = all(v == "ok" for v in checks.values())
        return JSONResponse(status_code=200 if ready else 503, content={"ready": ready, "checks": checks})

    return app


def _install_engine_busy_handler(app: FastAPI) -> None:
    """The chat or feed engine rate-limited Agora (429): answer 503 with Retry-After instead of a bare 500, so the
    web app can say "busy, try again" and nothing about the engine leaks (found by the 2026-12-11 server walks)."""
    from fastapi import Request
    from fastapi.responses import JSONResponse

    from agora.modules.bridge.http import BridgeError

    @app.exception_handler(BridgeError)
    async def _bridge_error(_: Request, exc: BridgeError):
        if exc.status == 429:
            log.warning("engine rate limit: %s", exc)
            return JSONResponse(status_code=503, headers={"Retry-After": "30"},
                                content={"detail": "Busy right now. Try again in a minute."})
        log.error("engine call failed: %s", exc)
        return JSONResponse(status_code=502, content={"detail": "Something went wrong. Try again."})

    from sqlalchemy.exc import DataError, OperationalError

    from agora.core.db import is_lock_failure

    @app.exception_handler(OperationalError)
    async def _row_busy(_: Request, exc: OperationalError):
        """Two people changed the same thing and this request lost (lock wait over, or a deadlock Postgres broke):
        nothing was saved and trying again works. Any other database failure stays a 500."""
        if not is_lock_failure(exc):
            raise exc
        log.warning("row busy: %s", type(exc.orig).__name__)
        return JSONResponse(status_code=503, headers={"Retry-After": "2"},
                            content={"detail": "Busy right now. Try again in a moment."})

    @app.exception_handler(DataError)
    async def _unstorable(_: Request, exc: DataError):
        """Postgres refuses the value itself (a NUL character in text or an id): the sender's mistake, not a crash.
        The value is never logged or echoed."""
        log.warning("value refused by the database: %s", type(exc.orig).__name__)
        return JSONResponse(status_code=400, content={"detail": "That text has characters that cannot be stored."})


def _install_llm_error_handler(app: FastAPI) -> None:
    """The AI gave no usable answer (agora.core.llm.LLMError) and the route did not handle it: 503 with a plain
    sentence for the member; Retry-After only when trying again can help."""
    from fastapi import Request
    from fastapi.responses import JSONResponse

    from agora.core.llm import LLMError

    @app.exception_handler(LLMError)
    async def _llm_error(_: Request, exc: LLMError):
        log.warning("AI call failed: %s (kind=%s)", type(exc).__name__, exc.kind)
        return JSONResponse(status_code=503, headers={"Retry-After": "30"} if exc.retryable else None,
                            content={"detail": exc.user_message})


def safe_validation_errors(errors: list[dict]) -> list[dict]:
    """Pen test #5: 422 bodies keep only {loc: [where, field name], msg, type}. FastAPI's default echoes the submitted
    value (`input`), validator context (`ctx`), docs links (`url`) and the full model path (nested indexes and model
    names). A message that quotes the submitted value is replaced by a generic one. The web app reads `loc` and `msg`
    (web/src/lib/api/http.ts errorMessage), so the shape stays compatible."""
    out: list[dict] = []
    for e in errors[:20]:
        loc = [x for x in e.get("loc") or () if isinstance(x, str)]
        where = loc[0] if loc and loc[0] in ("body", "query", "path", "header", "cookie") else "body"
        names = [x for x in loc[1:] if x != where] if loc and loc[0] == where else loc
        field = names[-1] if names else ""
        msg = str(e.get("msg") or "is not valid")
        value = e.get("input")
        if isinstance(value, (str, int, float)) and not isinstance(value, bool) and len(str(value)) >= 3 \
                and str(value) in msg:
            msg = "Value is not valid"
        out.append({"loc": [where, field] if field else [where], "msg": msg[:200], "type": str(e.get("type") or "")[:64]})
    return out


def _install_validation_handler(app: FastAPI) -> None:
    from fastapi import Request
    from fastapi.exceptions import RequestValidationError
    from fastapi.responses import JSONResponse

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": safe_validation_errors(list(exc.errors()))})


def _install_release_openapi(app: FastAPI) -> None:
    """/openapi.json (outside production) describes only what anyone may use: core and ga modules. Routes of `off`
    and cohort modules, their tags and the schemas only they use are left out, read from the release registry on
    every request (the gate answers 404 for those routes; the public document must not list them either)."""
    from fastapi.openapi.utils import get_openapi

    from agora.core import release
    from agora.core.release_gate import module_for_path

    full: dict = {}

    def public() -> dict:
        if not full:
            full.update(get_openapi(title=app.title, version=app.version, routes=app.routes))
        hidden = {n for n in release.state().modules if not release.may_use(n, None)}
        paths = {p: ops for p, ops in full.get("paths", {}).items() if module_for_path(p) not in hidden}
        schemas = full.get("components", {}).get("schemas", {})
        keep: set[str] = set()
        todo = _schema_refs(paths)
        while todo:
            name = todo.pop()
            if name in keep or name not in schemas:
                continue
            keep.add(name)
            todo |= _schema_refs(schemas[name])
        out = {k: v for k, v in full.items() if k not in ("paths", "components", "tags")}
        out["paths"] = paths
        if schemas:
            out["components"] = {**full["components"], "schemas": {k: v for k, v in schemas.items() if k in keep}}
        if full.get("tags"):
            out["tags"] = [t for t in full["tags"] if t.get("name") not in hidden]
        return out

    app.openapi = public  # type: ignore[method-assign]


def _schema_refs(node: object) -> set[str]:
    import json
    import re

    return set(re.findall(r'"#/components/schemas/([^"]+)"', json.dumps(node)))


def __getattr__(name: str) -> FastAPI:
    """`agora.main:app` is built on first access (PEP 562), not at import: the worker imports this module for
    `load_modules` and applies its own start check (worker.start_problems), so importing must not run the API's
    production refusal (found 2026-12-06: `--only @exec` workers could never start in production)."""
    if name == "app":
        built = create_app()
        globals()["app"] = built
        return built
    raise AttributeError(name)
