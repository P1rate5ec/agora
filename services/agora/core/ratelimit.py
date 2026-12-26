"""Rate limits (audit H6; review findings 4 and 5), used by the HTTP middleware in agora.core.http."""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qsl

from .agentlimits import DEFAULT_AGENT_IP_PER_MINUTE, DEFAULT_AGENT_TOKEN_PER_MINUTE, AgentLimits
from .config import Settings

log = logging.getLogger("agora.http")


# ---- rate limits (audit H6, Kimi H7) ---------------------------------------------------------------------------
# Three base limits, each a one-minute window:
#   ip    every request, by client IP (uvicorn runs with --proxy-headers, so behind Caddy this is the real client),
#         AGORA_IP_RATE_LIMIT_PER_MINUTE (default 600)
#   anon  requests that carry no plausible credential (no Authorization header, or one that is not a dev token or a
#         structurally valid JWT), by client IP: settings.anon_rate_limit_per_minute (AGORA_ANON_RATE_LIMIT_PER_MINUTE,
#         default 120). A junk Authorization header no longer skips it.
#   user  per signed-in member, applied by the auth dependency after the token is verified,
#         AGORA_USER_RATE_LIMIT_PER_MINUTE (default 600)
# plus per-class budgets for expensive routes (agora.core.costclasses, Kimi H7: search, auth, ai, external, upload,
# messaging), and module limiters built with `shared_limiter`. 0 disables a limit.
#
# Store. With AGORA_REDIS_URL set every counter is shared by all API processes and survives a restart: a FIXED
# one-minute window per key in Redis (bucket = epoch minute), counted with INCR + EXPIRE in one MULTI/EXEC pipeline
# (atomic; redis-py's pipeline() is transactional by default). A fixed window lets a client send up to twice the
# budget across a minute boundary; that is accepted. Redis keys are HMACs of the caller key with the server secret,
# so no IP, member id, email or token is ever written to Redis. AGORA_RATE_LIMIT_REDIS=0 keeps every counter
# in-process (a SLIDING 60 s window per process; the default without Redis, and what tests use).
#
# Failure (Kimi H7: chosen by risk). When Redis errors or times out, a FAIL-OPEN limiter (ip, anon, user, webhook,
# read routes) answers from its in-process sliding window; a FAIL-CLOSED limiter (the expensive and security-
# sensitive classes: search, auth, ai, external, upload, messaging, and module limiters of those classes) denies
# (429) until Redis answers again. The outage is logged once per limiter (scope and exception type only, never a key)
# and the recovery once; a circuit breaker stops calling a failing Redis for OPEN_SECONDS. A fail-closed limiter lets one
# probe call through to Redis at most once per PROBE_SECONDS while its circuit is open, so it reopens promptly.
#
# Caller keys. Per-IP counts group an IPv6 address by its /64 (one subscriber's network; an IPv4-mapped address counts
# as the IPv4 one). The agent OAuth token route counts its anonymous and `auth` budgets per (hash of client_id, IP),
# so the AI apps behind one provider egress do not share them; the general `ip` limit stays per IP, and the route has
# a per-IP ceiling over all client_ids together (oauth_token_ip_ceiling, fail closed). Owned AI agents
# share their owner's cost-class budgets. Outside AI agents' tokens have limits of their own (agora.core.agentlimits).
DEFAULT_IP_PER_MINUTE = 600
DEFAULT_USER_PER_MINUTE = 600
DEFAULT_WEBHOOK_PER_MINUTE = 3000
DEFAULT_OAUTH_TOKEN_IP_MULTIPLIER = 4
# Server-to-server webhooks that verify a signature or shared secret in the route (chat engine outgoing webhook, feed
# engine, Keycloak events, the chat push relay, payment and card providers). The engines post from one IP, so these
# paths are not counted as anonymous or per-IP traffic; they have their own per-IP limit (AGORA_WEBHOOK_RATE_LIMIT_
# PER_MINUTE, default 3000), and every call the route REJECTS (400/401/403: bad signature, secret or body) counts
# against `webhook_fail` (the anonymous limit, per IP): an IP that used it up gets 429 on webhook paths for the rest
# of the minute, so unsigned floods are still capped at the anonymous rate (review finding 5).
WEBHOOK_PATHS = re.compile(r"^/v1/(bridge/(zulip|mastodon)/events|account/keycloak/events|notifications/relay/zulip"
                           r"|payments/webhooks/[^/]+|escrow/webhooks/card)/?$")
WEBHOOK_REJECTED = (400, 401, 403)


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

    def blocked(self, key: str, now: float | None = None) -> bool:
        """True when `key` has used up its window (reads only; counts nothing)."""
        if self.per_minute <= 0:
            return False
        now = time.monotonic() if now is None else now
        with self._lock:
            q = self._hits.get(key)
            return q is not None and sum(1 for t in q if t > now - 60) >= self.per_minute


def _key_secret() -> bytes:
    from .config import get_settings

    s = get_settings()
    return hashlib.sha256(b"agora.ratelimit.key:" + (s.secrets_key or s.internal_webhook_secret).encode()).digest()


def hashed_key(key: str) -> str:
    """The form a caller key takes in Redis: an HMAC with the server secret (no IP, id, email or token in Redis)."""
    return hmac.new(_key_secret(), key.encode(), hashlib.sha256).hexdigest()[:32]


class RedisRateLimiter:
    """Fixed one-minute window shared by every process (INCR + EXPIRE in one MULTI/EXEC pipeline).

    When Redis fails: `fail_closed=False` answers from `fallback` (in process); `fail_closed=True` denies (Kimi H7).
    Circuit breaker (review finding 4): a failed call, or (fail-open limiters) one slower than SLOW_SECONDS, opens the
    circuit for OPEN_SECONDS; while it is open Redis is not called, so a slow or dead Redis costs at most one socket
    timeout per OPEN_SECONDS per process. The middleware calls Redis limiters through a worker thread
    (`allow_async`), never on the event loop."""

    SLOW_SECONDS = 0.1
    OPEN_SECONDS = 30.0
    PROBE_SECONDS = 1.0  # fail-closed only: one call to Redis at most this often while the circuit is open

    def __init__(self, client: Any, scope: str, per_minute: int, fallback: AnonRateLimiter,
                 fail_closed: bool = False) -> None:
        self.client, self.scope, self.per_minute, self.fallback = client, scope, per_minute, fallback
        self.fail_closed = fail_closed
        self._open_until = 0.0
        self._next_probe = 0.0
        self._probe_lock = threading.Lock()
        self._degraded = False
        self.trips = 0

    def circuit_open(self) -> bool:
        return time.monotonic() < self._open_until

    def probe_due(self) -> bool:
        """Fail-closed and circuit open: is it time to let one call through to see whether Redis answers again?"""
        return self.fail_closed and self.circuit_open() and time.monotonic() >= self._next_probe

    def _take_probe(self) -> bool:
        with self._probe_lock:
            if not self.probe_due():
                return False
            self._next_probe = time.monotonic() + self.PROBE_SECONDS
            return True

    def uses_redis_now(self) -> bool:
        """Would a call now go to Redis (circuit closed, or a fail-closed probe is due)?"""
        return self.per_minute > 0 and (not self.circuit_open() or self.probe_due())

    def _trip(self, why: str) -> None:
        if not self.circuit_open():
            self.trips += 1
        if not self._degraded:  # log once per outage, not once per request or per circuit period
            self._degraded = True
            log.warning("rate limiter %s: redis %s; %s until it answers", self.scope, why,
                        "denying" if self.fail_closed else "using the in-process limiter")
        self._open_until = time.monotonic() + self.OPEN_SECONDS
        self._next_probe = time.monotonic() + self.PROBE_SECONDS

    def _ok(self, t0: float) -> None:
        if not self.fail_closed and time.monotonic() - t0 > self.SLOW_SECONDS:
            self._trip("slow")  # fail-open only: a slow but working Redis never denies a fail-closed class
        else:
            self._open_until = 0.0  # a successful probe closes the circuit
        if self._degraded and not self.circuit_open():
            self._degraded = False
            log.info("rate limiter %s: redis answers again", self.scope)

    def _rkey(self, key: str, now: float | None) -> str:
        return f"agora:rl:{self.scope}:{int((time.time() if now is None else now) // 60)}:{hashed_key(key)}"

    def _unavailable_allow(self, key: str) -> bool:
        return False if self.fail_closed else self.fallback.allow(key)

    def allow(self, key: str, now: float | None = None) -> bool:
        if self.per_minute <= 0:
            return True
        if self.circuit_open() and not self._take_probe():
            return self._unavailable_allow(key)
        rkey = self._rkey(key, now)
        t0 = time.monotonic()
        try:
            pipe = self.client.pipeline()  # transaction=True by default in redis-py: MULTI/EXEC, atomic
            pipe.incr(rkey)
            pipe.expire(rkey, 120)
            count = int(pipe.execute()[0])
        except Exception as exc:  # noqa: BLE001 - Redis down: fail open (in process) or closed, by risk
            self._trip(f"unavailable ({type(exc).__name__})")
            return self._unavailable_allow(key)
        self._ok(t0)
        return count <= self.per_minute

    def blocked(self, key: str, now: float | None = None) -> bool:
        """True when `key` has used up this window (reads only; counts nothing)."""
        if self.per_minute <= 0:
            return False
        if self.circuit_open() and not self._take_probe():
            return True if self.fail_closed else self.fallback.blocked(key)
        t0 = time.monotonic()
        try:
            raw = self.client.get(self._rkey(key, now))
        except Exception as exc:  # noqa: BLE001
            self._trip(f"unavailable ({type(exc).__name__})")
            return True if self.fail_closed else self.fallback.blocked(key)
        self._ok(t0)
        return int(raw or 0) >= self.per_minute


async def allow_async(limiter: Any, key: str) -> bool:
    """`limiter.allow(key)` from async code: an in-process limiter (or a Redis one with its circuit open) answers
    inline; a Redis call runs in the thread pool so a slow Redis never blocks the event loop (review finding 4)."""
    if isinstance(limiter, RedisRateLimiter) and limiter.uses_redis_now():
        from starlette.concurrency import run_in_threadpool

        return await run_in_threadpool(limiter.allow, key)
    return limiter.allow(key)


async def blocked_async(limiter: Any, key: str) -> bool:
    if isinstance(limiter, RedisRateLimiter) and limiter.uses_redis_now():
        from starlette.concurrency import run_in_threadpool

        return await run_in_threadpool(limiter.blocked, key)
    return limiter.blocked(key)


@dataclass
class RateLimits:
    ip: Any
    anon: Any
    user: Any
    webhook: Any = None  # signed engine/provider webhooks, by client IP (finding 5)
    webhook_fail: Any = None  # rejected webhook calls (bad signature), by client IP
    classes: dict[str, Any] = field(default_factory=dict)  # cost-class budgets (agora.core.costclasses)
    client: Any = None  # the shared Redis client, or None (in-process store)
    shared: dict[str, Any] = field(default_factory=dict)  # module limiters built by `shared_limiter`, by scope
    agents: AgentLimits | None = None  # accepted outside-agent tokens (agora.core.agentlimits)
    oauth_ip: Any = None  # the agent OAuth token route, every client_id together, by client IP (None: off)


def _redis_client(settings: Settings) -> Any:
    if not settings.redis_url or os.environ.get("AGORA_RATE_LIMIT_REDIS", "1").strip() in ("0", "false"):
        return None
    try:
        import redis

        return redis.Redis.from_url(settings.redis_url, socket_timeout=0.5, socket_connect_timeout=0.5)
    except Exception as exc:  # noqa: BLE001 - missing package or bad URL: in-process limits
        log.warning("rate limiter: no redis client (%s)", type(exc).__name__)
        return None


def make_limiter(client: Any, scope: str, per_minute: int, fail_closed: bool = False,
                 local: AnonRateLimiter | None = None) -> Any:
    """One limiter on the shared store: Redis when `client` is set, else the in-process `local` (made if None)."""
    local = local if local is not None else AnonRateLimiter(per_minute)
    return RedisRateLimiter(client, scope, per_minute, local, fail_closed) if client is not None else local


def build_rate_limits(settings: Settings, redis_client: Any = None) -> RateLimits:
    from .costclasses import class_budgets

    per = {"ip": _env_int("AGORA_IP_RATE_LIMIT_PER_MINUTE", DEFAULT_IP_PER_MINUTE),
           "anon": settings.anon_rate_limit_per_minute,
           "user": _env_int("AGORA_USER_RATE_LIMIT_PER_MINUTE", DEFAULT_USER_PER_MINUTE),
           "webhook": _env_int("AGORA_WEBHOOK_RATE_LIMIT_PER_MINUTE", DEFAULT_WEBHOOK_PER_MINUTE),
           "webhook_fail": settings.anon_rate_limit_per_minute}
    client = redis_client if redis_client is not None else _redis_client(settings)
    built: dict[str, Any] = {scope: make_limiter(client, scope, n) for scope, n in per.items()}  # fail open
    classes = {name: make_limiter(client, f"class_{name}", n, fail_closed)
               for name, (n, fail_closed) in class_budgets().items()}
    auth_budget = class_budgets().get("auth", (0, True))[0]
    ceiling = oauth_token_ip_ceiling(auth_budget)
    oauth_ip = make_limiter(client, "oauth_token_ip", ceiling, True) if ceiling > 0 else None
    agents = AgentLimits(  # fail open like the per-member limit
        make_limiter(client, "agent", _env_int("AGORA_AGENT_TOKEN_RATE_LIMIT_PER_MINUTE", DEFAULT_AGENT_TOKEN_PER_MINUTE)),
        make_limiter(client, "agent_ip", _env_int("AGORA_AGENT_IP_RATE_LIMIT_PER_MINUTE", DEFAULT_AGENT_IP_PER_MINUTE)))
    return RateLimits(**built, classes=classes, client=client, oauth_ip=oauth_ip, agents=agents)


def oauth_token_ip_ceiling(auth_budget: int) -> int:
    """Per-IP ceiling on the agent OAuth token route, summed over every client_id: AGORA_OAUTH_TOKEN_IP_PER_MINUTE
    when set, else AGORA_OAUTH_TOKEN_IP_MULTIPLIER (default 4) times the `auth` class budget. The client_id is not
    verified before the route, so per-client buckets alone would let a caller mint fresh budgets by varying it."""
    explicit = _env_int("AGORA_OAUTH_TOKEN_IP_PER_MINUTE", -1)
    if explicit >= 0:
        return explicit
    return max(0, auth_budget) * max(0, _env_int("AGORA_OAUTH_TOKEN_IP_MULTIPLIER", DEFAULT_OAUTH_TOKEN_IP_MULTIPLIER))


def _app_client(app_state: Any) -> Any:
    limits = getattr(app_state, "rate_limits", None)
    client = getattr(limits, "client", None)
    if client is None:  # an app (or a test stub) built before `client` existed: take the anonymous limiter's
        anon = getattr(limits, "anon", None)
        client = anon.client if isinstance(anon, RedisRateLimiter) else None
    return client


def shared_limiter(app_state: Any, scope: str, per_minute: int, cost_class: str = "read",
                   local: AnonRateLimiter | None = None) -> Any:
    """The one way a module gets an extra limiter (Kimi H7). Built on the app's store: Redis-backed and shared by
    every API process when the app has a Redis client, else `local` (or a new in-process limiter). `cost_class`
    (agora.core.costclasses) decides what happens when Redis fails: an expensive or security-sensitive class denies,
    "read" falls back to `local`. Cached per (app, scope); rebuilt when the budget or the client changes.
    Callers count with `.allow(key)`; keys are hashed before they reach Redis, but should not carry raw emails or
    tokens anyway (HMAC them, as the modules do)."""
    from .costclasses import fails_closed

    client = _app_client(app_state)
    if client is None and local is not None:
        local.per_minute = per_minute
        return local
    limits = getattr(app_state, "rate_limits", None)
    cache: dict[str, Any] = getattr(limits, "shared", None) if isinstance(limits, RateLimits) else None  # type: ignore[assignment]
    if cache is None:
        cache = getattr(app_state, "agora_shared_limiters", None) or {}
        try:
            app_state.agora_shared_limiters = cache
        except AttributeError:  # a state object that takes no attributes: no cache
            pass
    closed = fails_closed(cost_class)
    lim = cache.get(scope)
    if isinstance(lim, RedisRateLimiter):
        stale = lim.client is not client or lim.per_minute != per_minute or lim.fail_closed != closed
    else:
        stale = lim is None or client is not None or lim.per_minute != per_minute
    if stale:
        lim = cache[scope] = make_limiter(client, scope, per_minute, closed, local)
    return lim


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


def ip_bucket(host: str) -> str:
    """The per-IP caller key: an IPv6 address grouped by its /64, an IPv4-mapped one as the IPv4 address; anything
    that is not an IP address (a test client name, "unknown") as given."""
    try:
        addr = ipaddress.ip_address((host or "").strip())
    except ValueError:
        return host
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None:
            return str(addr.ipv4_mapped)
        return str(ipaddress.IPv6Network(f"{addr}/64", strict=False))
    return str(addr)


OAUTH_TOKEN_PATH = re.compile(r"^/v1/byoagent/oauth/token/?$")


def oauth_client_key(body: bytes, content_type: str, authorization: str | None) -> str:
    """A short hash of the client_id of an OAuth token request (form or JSON body, or HTTP Basic), "-" without one.
    Only used to key rate limits; never logged."""
    cid = ""
    if authorization and authorization.lower().startswith("basic "):
        try:
            cid = base64.b64decode(authorization.split(" ", 1)[1].strip()).decode("utf-8", "replace").split(":", 1)[0]
        except (ValueError, binascii.Error):
            cid = ""
    if not cid:
        raw = body[:16_384].decode("utf-8", "replace")
        if "json" in (content_type or ""):
            try:
                data = json.loads(raw)
            except ValueError:
                data = None
            cid = str(data.get("client_id") or "") if isinstance(data, dict) else ""
        else:
            cid = dict(parse_qsl(raw, keep_blank_values=True)).get("client_id", "")
    return hashed_key("oauth-client:" + cid[:256])[:16] if cid else "-"


def check_user_rate(request: Any, user_id: str, budget_id: str | None = None) -> bool:
    """Per-member limits, called by the auth dependency after the token is verified. True = allowed.
    The general per-member limit, then the budget of the route's cost class (Kimi H7), if it has one, counted for
    `budget_id` (an owned AI agent's owner, so several agents do not multiply a member's budget)."""
    limits = getattr(getattr(getattr(request, "app", None), "state", None), "rate_limits", None)
    if limits is None:
        return True
    if not limits.user.allow(f"u:{user_id}"):
        return False
    from .costclasses import PER_IP_ALWAYS, classify

    name = classify(getattr(request, "method", ""), getattr(getattr(request, "url", None), "path", "") or "")
    if name in PER_IP_ALWAYS:  # counted per IP by the middleware
        return True
    lim = (getattr(limits, "classes", None) or {}).get(name or "")
    return lim is None or lim.allow(f"u:{budget_id or user_id}")
