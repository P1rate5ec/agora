"""HTTP hardening middleware: request ids + access log (no bodies), security headers, CORS from settings,
and rate limits by client IP (all requests), for anonymous requests, and per member (see "rate limits" below).

Log hygiene (OPSEC P1-2): logs never say who looked at whom. `RedactingLogFilter` (installed on the app's and
uvicorn's loggers and handlers) drops client IPs, query strings, and replaces id path segments with `{id}`."""
from __future__ import annotations

import logging
import os
import re
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .config import Settings

log = logging.getLogger("agora.http")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}
# Explicit upload routes that may exceed the default body limit (method POST/PUT, regex on the path).
UPLOAD_PATH_PATTERNS = (re.compile(r"^/v1/publishing/manuscripts/[^/]+/figures$"),)
_EXEMPT = ("/docs", "/redoc", "/openapi.json")

# ---- log redaction ---------------------------------------------------------------------------------------------
# Ids are uuid4 hex (agora.core.ids.new_id), optionally "<prefix>_", or dashed UUIDs (Keycloak subs, external ids).
_ID_SEGMENT = re.compile(r"^(?:[A-Za-z]{1,16}_)?(?:[0-9a-fA-F]{32}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})$")
_ID_ANYWHERE = re.compile(r"(?<![0-9A-Za-z])(?:[A-Za-z]{1,16}_)?(?:[0-9a-fA-F]{32}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}"
                          r"-[0-9a-fA-F]{12})(?![0-9A-Za-z])")
_IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?(?![\d.])")
_IPV6 = re.compile(r"(?<![0-9A-Za-z:])(?:(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}"
                   r"|(?:[0-9a-fA-F]{1,4}:){0,6}[0-9a-fA-F]{0,4}::(?:[0-9a-fA-F]{1,4}:){0,6}[0-9a-fA-F]{0,4})(?![0-9A-Za-z:])")
_PATHISH = re.compile(r"/[^\s\"']*")


def redact_path(path: str) -> str:
    """'/v1/profile/<uuid>?x=1' -> '/v1/profile/{id}': no query string, id segments replaced."""
    path = path.split("?", 1)[0]
    return "/".join("{id}" if _ID_SEGMENT.match(seg) else seg for seg in path.split("/"))


def redact_text(text: str) -> str:
    """Remove IPs and ids from a free-form log message; paths lose their query strings."""
    text = _PATHISH.sub(lambda m: m.group(0).split("?", 1)[0], text)
    text = _ID_ANYWHERE.sub("{id}", text)
    text = _IPV4.sub("[ip]", text)
    return _IPV6.sub("[ip]", text)


class RedactingLogFilter(logging.Filter):
    """Never drops a record; rewrites it. uvicorn's access records keep their 5-tuple args (its formatter unpacks
    them) with the client address blanked and the path redacted; other records are formatted, then redacted."""

    def filter(self, record: logging.LogRecord) -> bool:
        if getattr(record, "_agora_redacted", False):
            return True
        try:
            args = record.args
            if record.name == "uvicorn.access" and isinstance(args, tuple) and len(args) == 5:
                record.args = ("-", args[1], redact_path(str(args[2])), args[3], args[4])
            else:
                record.msg, record.args = redact_text(record.getMessage()), ()
            if record.exc_info and not record.exc_text:  # tracebacks can quote ids from exception messages
                record.exc_text = redact_text(logging.Formatter().formatException(record.exc_info))
        except Exception:  # noqa: BLE001 - a bad record must not break logging, but must not leak either
            record.msg, record.args = "[unformattable log record redacted]", ()
        record._agora_redacted = True
        return True


_REDACTOR = RedactingLogFilter()
_REDACTED_LOGGERS = ("agora", "uvicorn", "uvicorn.access", "uvicorn.error", "fastapi")


def install_log_redaction() -> None:
    """Idempotent. Logger-level filters catch records logged on those loggers; handler-level filters (root and
    uvicorn handlers) catch records propagated from any child logger, including other modules' loggers."""
    targets = [logging.getLogger(n) for n in _REDACTED_LOGGERS] + [logging.getLogger()]
    last = logging.lastResort  # used when the root logger has no handler (the default under uvicorn)
    if last is not None and _REDACTOR not in last.filters:
        last.addFilter(_REDACTOR)
    for lg in targets:
        if _REDACTOR not in lg.filters:
            lg.addFilter(_REDACTOR)
        for h in lg.handlers:
            if _REDACTOR not in h.filters:
                h.addFilter(_REDACTOR)


# ---- rate limits (audit H6) ------------------------------------------------------------------------------------
# Three limits, each a one-minute window:
#   ip    every request, by client IP (uvicorn runs with --proxy-headers, so behind Caddy this is the real client),
#         AGORA_IP_RATE_LIMIT_PER_MINUTE (default 600)
#   anon  requests that carry no plausible credential (no Authorization header, or one that is not a dev token or a
#         structurally valid JWT), by client IP: settings.anon_rate_limit_per_minute (AGORA_ANON_RATE_LIMIT_PER_MINUTE,
#         default 120). A junk Authorization header no longer skips it.
#   user  per signed-in member, applied by the auth dependency after the token is verified,
#         AGORA_USER_RATE_LIMIT_PER_MINUTE (default 600)
# 0 disables a limit. With AGORA_REDIS_URL set the counters are shared across processes (fixed window in Redis);
# AGORA_RATE_LIMIT_REDIS=0 keeps them in-process. If Redis fails, the in-process limiter answers.
DEFAULT_IP_PER_MINUTE = 600
DEFAULT_USER_PER_MINUTE = 600


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


class AnonRateLimiter:
    """Sliding one-minute window per key, in process. Keys whose window is empty are evicted, and a full sweep runs
    whenever the map grows past `max_keys`, so the map cannot grow without bound."""

    def __init__(self, per_minute: int, max_keys: int = 50_000) -> None:
        self.per_minute = per_minute
        self.max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return len(self._hits)

    def _sweep(self, now: float) -> None:
        for key in list(self._hits):
            q = self._hits[key]
            while q and q[0] <= now - 60:
                q.popleft()
            if not q:
                del self._hits[key]

    def allow(self, key: str, now: float | None = None) -> bool:
        if self.per_minute <= 0:
            return True
        now = time.monotonic() if now is None else now
        with self._lock:
            q = self._hits.get(key)
            if q is not None:
                while q and q[0] <= now - 60:
                    q.popleft()
            if q is None or not q:
                if len(self._hits) >= self.max_keys:
                    self._sweep(now)
                q = self._hits[key] = deque()
            if len(q) >= self.per_minute:
                return False
            q.append(now)
            return True


class RedisRateLimiter:
    """Fixed one-minute window shared by every process (INCR + EXPIRE). Falls back to `fallback` when Redis fails."""

    def __init__(self, client: Any, scope: str, per_minute: int, fallback: AnonRateLimiter) -> None:
        self.client, self.scope, self.per_minute, self.fallback = client, scope, per_minute, fallback

    def allow(self, key: str, now: float | None = None) -> bool:
        if self.per_minute <= 0:
            return True
        window = int((time.time() if now is None else now) // 60)
        rkey = f"agora:rl:{self.scope}:{window}:{key}"
        try:
            pipe = self.client.pipeline()
            pipe.incr(rkey)
            pipe.expire(rkey, 120)
            count = int(pipe.execute()[0])
        except Exception as exc:  # noqa: BLE001 - Redis down: limit in process instead of failing open or closed
            log.warning("rate limiter: redis unavailable (%s), using the in-process limiter", type(exc).__name__)
            return self.fallback.allow(key)
        return count <= self.per_minute


@dataclass
class RateLimits:
    ip: Any
    anon: Any
    user: Any


def _redis_client(settings: Settings) -> Any:
    if not settings.redis_url or os.environ.get("AGORA_RATE_LIMIT_REDIS", "1").strip() in ("0", "false"):
        return None
    try:
        import redis

        return redis.Redis.from_url(settings.redis_url, socket_timeout=0.5, socket_connect_timeout=0.5)
    except Exception as exc:  # noqa: BLE001 - missing package or bad URL: in-process limits
        log.warning("rate limiter: no redis client (%s)", type(exc).__name__)
        return None


def build_rate_limits(settings: Settings, redis_client: Any = None) -> RateLimits:
    per = {"ip": _env_int("AGORA_IP_RATE_LIMIT_PER_MINUTE", DEFAULT_IP_PER_MINUTE),
           "anon": settings.anon_rate_limit_per_minute,
           "user": _env_int("AGORA_USER_RATE_LIMIT_PER_MINUTE", DEFAULT_USER_PER_MINUTE)}
    client = redis_client if redis_client is not None else _redis_client(settings)
    built: dict[str, Any] = {}
    for scope, n in per.items():
        local = AnonRateLimiter(n)
        built[scope] = RedisRateLimiter(client, scope, n, local) if client is not None else local
    return RateLimits(**built)


def has_plausible_credential(authorization: str | None) -> bool:
    """True for "Bearer dev:..." or a bearer token that passes the JWT structure check. Anything else counts as
    anonymous for the rate limit (whether it is VALID is decided later by the auth dependency)."""
    if not authorization or not authorization.lower().startswith("bearer "):
        return False
    token = authorization.split(" ", 1)[1].strip()
    if token.startswith("dev:"):
        return True
    from .auth import MalformedToken, precheck_jwt

    try:
        precheck_jwt(token)
    except MalformedToken:
        return False
    return True


def check_user_rate(request: Any, user_id: str) -> bool:
    """Per-member limit, called by the auth dependency after the token is verified. True = allowed."""
    limits = getattr(getattr(getattr(request, "app", None), "state", None), "rate_limits", None)
    return limits is None or limits.user.allow(f"u:{user_id}")


def _too_many(rid: str, path: str) -> JSONResponse:
    resp = JSONResponse(status_code=429, content={"detail": "too many requests"}, headers={"Retry-After": "60"})
    _decorate(resp, rid, path)
    return resp


def install_middleware(app: FastAPI, settings: Settings) -> None:
    limits = build_rate_limits(settings)
    app.state.rate_limits = limits
    app.state.anon_limiter = limits.anon
    install_log_redaction()

    @app.middleware("http")
    async def _hardening(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        if len(rid) > 64 or not rid.replace("-", "").isalnum():
            rid = uuid.uuid4().hex
        start = time.perf_counter()
        if request.method != "OPTIONS":
            client = request.client.host if request.client else "unknown"
            if not limits.ip.allow(f"ip:{client}"):
                return _too_many(rid, request.url.path)
            if not has_plausible_credential(request.headers.get("authorization")) and not limits.anon.allow(
                    f"anon:{client}"):
                return _too_many(rid, request.url.path)
        response = await call_next(request)
        _decorate(response, rid, request.url.path)
        # Path only, ids replaced: no query string (may carry tokens), no member ids, no client IP, never bodies.
        log.info("rid=%s %s %s %s %.1fms", rid, request.method, redact_path(request.url.path), response.status_code,
                 (time.perf_counter() - start) * 1000, extra={"_agora_redacted": True})  # keep rid intact
        return response

    app.add_middleware(BodySizeLimitMiddleware, limit=settings.max_body_bytes, upload_limit=settings.upload_max_body_bytes)

    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    if origins:
        from fastapi.middleware.cors import CORSMiddleware

        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True,
                           allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
                           allow_headers=["Authorization", "Content-Type", "X-Request-Id"], expose_headers=["X-Request-Id"])


def _decorate(response, rid: str, path: str) -> None:
    response.headers["X-Request-Id"] = rid
    if not path.startswith(_EXEMPT):
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)


class BodySizeLimitMiddleware:
    """Pure ASGI middleware: 413 when a request body exceeds the limit, by Content-Length up front and by counting
    bytes for chunked/streamed bodies. Upload routes in UPLOAD_PATH_PATTERNS get `upload_limit`."""

    def __init__(self, app, limit: int, upload_limit: int) -> None:
        self.app, self.limit, self.upload_limit = app, limit, upload_limit

    def _limit_for(self, scope) -> int:
        path = scope.get("path", "")
        if scope.get("method") in ("POST", "PUT") and any(p.match(path) for p in UPLOAD_PATH_PATTERNS):
            return max(self.limit, self.upload_limit)
        return self.limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or self.limit <= 0:
            return await self.app(scope, receive, send)
        limit = self._limit_for(scope)
        headers = dict(scope.get("headers") or [])
        declared = headers.get(b"content-length")
        if declared is not None:
            try:
                if int(declared) > limit:
                    return await self._reject(send)
            except ValueError:
                return await self._reject(send, 400)
        seen = 0
        started = rejected = False

        async def counting_receive():
            nonlocal seen, rejected
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit and not rejected:
                    rejected = True
                    if not started:
                        await self._reject(send)
                    return {"type": "http.disconnect"}  # the app stops reading; its late output is dropped
            return msg

        async def tracking_send(msg):
            nonlocal started
            if rejected:
                return
            if msg["type"] == "http.response.start":
                started = True
            await send(msg)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except Exception:
            if not rejected:
                raise

    @staticmethod
    async def _reject(send, status: int = 413) -> None:
        body = b'{"detail":"request body too large"}' if status == 413 else b'{"detail":"bad content-length"}'
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                (b"connection", b"close")]})
        await send({"type": "http.response.body", "body": body})
