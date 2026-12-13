"""Join rate limits on the shared limiter (core.ratelimit): Redis-backed and shared by every API process when the
app has Redis (AGORA_REDIS_URL), else in process. Cost class "auth": while a configured Redis is unreachable joins
are refused (Kimi H7).

Keys are keyed hashes: the network prefix of the caller (/24 IPv4, /48 IPv6) and the normalised address, each an
HMAC with a server secret. Neither the IP nor the address is written to the database or the Redis key.
The app-wide anonymous limit (core.http, 120/min/IP by default) applies on top.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
from typing import Any

from agora.core.config import get_settings
from agora.core.ratelimit import shared_limiter

from .config import waitlist_settings


def _key() -> bytes:
    s = get_settings()
    return hashlib.sha256(b"agora.waitlist.ratelimit:" + (s.secrets_key or s.internal_webhook_secret).encode()).digest()


def keyed(kind: str, value: str) -> str:
    return hmac.new(_key(), f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()[:32]


def network_prefix(ip: str | None) -> str:
    if not ip:
        return "unknown"
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return "invalid"
    bits = 24 if addr.version == 4 else 48
    return str(ipaddress.ip_network(f"{addr}/{bits}", strict=False))


def _limiters(app_state: Any) -> dict[str, Any]:
    """Core shared limiters, cost class "auth" (sign-up adjacent): denied while a configured Redis is unreachable."""
    s = waitlist_settings()
    want = {"waitlist_net": s.join_per_minute, "waitlist_addr": s.join_per_minute_per_address}
    return {scope: shared_limiter(app_state, scope, n, "auth") for scope, n in want.items()}


def allow_join(app_state: Any, ip: str | None, email: str) -> bool:
    """Counts one join attempt for the caller's network and for the address; False when either is used up.
    Called from a sync route (FastAPI's thread pool), so a Redis round trip never blocks the event loop."""
    lim = _limiters(app_state)
    ok_net = lim["waitlist_net"].allow(keyed("net", network_prefix(ip)))
    ok_addr = lim["waitlist_addr"].allow(keyed("addr", email))
    return ok_net and ok_addr
