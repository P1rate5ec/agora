"""Rate limits for outside AI agents (`Bearer agt_...`) on the routes that accept such a token.

Hosted AI apps call from a few shared provider addresses, so an address is not a caller there. A token the route has
accepted before is counted on its own:
  agent     per token (hash), AGORA_AGENT_TOKEN_RATE_LIMIT_PER_MINUTE (default 120)
  agent_ip  all accepted tokens of one address together, AGORA_AGENT_IP_RATE_LIMIT_PER_MINUTE (default 3000)
A token this process has not seen accepted yet counts as an anonymous request, per address (`ip` and `anon`), like any
other unverified credential: inventing tokens buys nothing, and the check happens before any database work. The
first 2xx answer of the route itself (it authenticates every call) makes the token known; a 401 makes it unknown
again and is counted as anonymous. Only a hash of the token is kept, in memory. Being known changes the budget,
never access. The module's own limits per agent and per owner (byoagent.service.check_limits) apply on top.
"""
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

DEFAULT_AGENT_TOKEN_PER_MINUTE = 120
DEFAULT_AGENT_IP_PER_MINUTE = 3000
# POST only, and only routes that authenticate the token before they answer 2xx.
AGENT_CALL_PATH = re.compile(r"^/v1/byoagent/(mcp|a2a/[^/]+)/?$")
AGENT_TOKEN = re.compile(r"^agt_[A-Za-z0-9_-]{32,196}$")


def agent_call_key(method: str, path: str, authorization: str | None) -> str | None:
    """The hashed key of a well-formed agent token on an agent route, else None."""
    if method != "POST" or not authorization or not authorization.lower().startswith("bearer ") \
            or not AGENT_CALL_PATH.match(path):
        return None
    token = authorization.split(" ", 1)[1].strip()
    if not AGENT_TOKEN.match(token):
        return None
    from .ratelimit import hashed_key

    return hashed_key("agent-token:" + token)


class KnownTokens:
    """Hashes of tokens the route accepted, most recently used last; bounded, and forgotten after `ttl` seconds."""

    def __init__(self, max_keys: int = 50_000, ttl: float = 86_400) -> None:
        self.max_keys, self.ttl = max_keys, ttl
        self._seen: OrderedDict[str, float] = OrderedDict()
        self._lock = threading.Lock()

    def __contains__(self, key: str) -> bool:
        with self._lock:
            at = self._seen.get(key)
            return at is not None and time.monotonic() - at < self.ttl

    def __len__(self) -> int:
        return len(self._seen)

    def add(self, key: str) -> None:
        with self._lock:
            self._seen[key] = time.monotonic()
            self._seen.move_to_end(key)
            while len(self._seen) > self.max_keys:
                self._seen.popitem(last=False)

    def discard(self, key: str) -> None:
        with self._lock:
            self._seen.pop(key, None)


@dataclass
class AgentLimits:
    token: Any  # per accepted token
    ip: Any  # every accepted token of one address
    known: KnownTokens = field(default_factory=KnownTokens)

    async def allow(self, key: str, client: str) -> bool:
        from .ratelimit import allow_async

        return await allow_async(self.token, f"agt:{key}") and await allow_async(self.ip, f"agtip:{client}")
