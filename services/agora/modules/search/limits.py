"""Search rate limits (pen test #3: walking the member list through /v1/search).

- Every search: RATE_LIMIT a minute per member (moderation's DB-backed `allow_action` when present, else the core
  in-process limiter).
- People searches (type people, or the people part of type all), on top: PEOPLE_PER_MINUTE a minute per member on the
  app's shared core limiter (core.ratelimit.shared_limiter, cost class "search": Redis-backed and shared by every API
  process when the app has Redis, denying while that Redis is unreachable; else in process), and PEOPLE_PER_DAY a day per member
  (moderation's DB window, so it holds across processes and restarts). Keys are HMACs of the member id, so no member
  id is written into Redis.
"""
from __future__ import annotations

import hashlib
import hmac
from typing import Any

from sqlalchemy.orm import Session

from agora.core.config import get_settings
from agora.core.ratelimit import AnonRateLimiter, shared_limiter

from .deps import lazy, log

RATE_LIMIT, RATE_WINDOW_S = 60, 60
PEOPLE_PER_MINUTE = 20
PEOPLE_PER_DAY = 400
SCOPE = "search_people"
local_all = AnonRateLimiter(RATE_LIMIT)
local_people = AnonRateLimiter(PEOPLE_PER_MINUTE)


class RateLimited(Exception):
    """A search limit is used up (the route answers 429)."""


def reset() -> None:
    """Tests only: forget the in-process counts."""
    local_all._hits.clear()
    local_people._hits.clear()


def keyed(user_id: str) -> str:
    s = get_settings()
    secret = hashlib.sha256(b"agora.search.ratelimit:" + (s.secrets_key or s.internal_webhook_secret).encode()).digest()
    return hmac.new(secret, f"member:{user_id}".encode(), hashlib.sha256).hexdigest()[:32]


def _allow_db(db: Session, user_id: str, action: str, limit: int, window_s: int) -> bool | None:
    """moderation's DB window; None when that module is missing or failing."""
    mod = lazy("moderation.api")
    fn = getattr(mod, "allow_action", None) if mod else None
    if fn is None:
        return None
    try:
        return bool(fn(db, user_id, action, limit, window_s))
    except Exception:  # noqa: BLE001
        log.warning("search: shared rate limit unavailable, using the local one")
        return None


def allow(db: Session, user_id: str, limit: int = RATE_LIMIT, window_s: int = RATE_WINDOW_S) -> bool:
    """The per-minute limit on every search."""
    local_all.per_minute = limit
    ok = _allow_db(db, user_id, "search", limit, window_s)
    return local_all.allow(keyed(user_id)) if ok is None else ok


def _people_limiter(app_state: Any) -> Any:
    """The core shared limiter (cost class "search": denies while a configured Redis is unreachable)."""
    return shared_limiter(app_state, SCOPE, PEOPLE_PER_MINUTE, "search", local_people)


def take_people(db: Session, app_state: Any, user_id: str) -> None:
    """Counts one people search; raises RateLimited when the minute or the day is used up."""
    local_people.per_minute = PEOPLE_PER_MINUTE
    if not _people_limiter(app_state).allow(keyed(user_id)):
        raise RateLimited("You are searching for people very fast. Wait a minute and try again.")
    ok = _allow_db(db, user_id, "search.people", PEOPLE_PER_DAY, 86_400)
    if ok is False:
        raise RateLimited("You have searched for people many times today. Try again tomorrow.")
    if ok is None and get_settings().is_production:
        # The daily cap cannot be counted (its store is failing): no people search rather than an uncapped one.
        log.error("safety_check_failed check=search_daily_cap")
        raise RateLimited("People search is not available right now. Try again in a few minutes.")
