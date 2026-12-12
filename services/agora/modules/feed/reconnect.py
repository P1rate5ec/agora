"""Expired or revoked feed-engine tokens (Kimi M9). The member's token is per user and kept server-side.

When the engine answers 401 (or a 403 that names the token or its scope) for a member's own token, the link is marked
`needs_reconnect`, the stored token is dropped and no feed call is made for that member until they connect again
(`account.feed_linked` clears the mark). The API then gives the existing "connect your feed" answer. A 5xx, a
timeout or any other error is an engine outage and changes nothing.
"""
from __future__ import annotations

import functools
import inspect
import logging
from collections.abc import Callable
from typing import Any

from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.bridge import get_social_bridge
from agora.core.ids import utcnow
from agora.core.models import User

from .models import FeedLinkState

log = logging.getLogger("agora.feed.reconnect")
DETAIL = "Your feed connection expired or was revoked. Connect your feed again (Settings > Connect your feed)."
_TOKEN_WORDS = ("token", "scope", "revoked", "expired")


def is_token_failure(exc: BaseException | None) -> str:
    """"token_rejected" / "token_missing" if `exc` (or its cause) says the member's own token is no good, else ''."""
    seen = 0
    while exc is not None and seen < 4:
        status = getattr(exc, "status", None)
        text = f"{getattr(exc, 'detail', '')} {exc}".lower()
        if status == 401 or (status == 403 and any(w in text for w in _TOKEN_WORDS)):
            return "token_rejected"
        if status is None and "no user token stored" in text:
            return "token_missing"
        exc, seen = exc.__cause__, seen + 1
    return ""


def needs_reconnect(db: Session, user_id: str) -> bool:
    row = db.execute(select(FeedLinkState).where(FeedLinkState.user_id == user_id)).scalar_one_or_none()
    return bool(row and row.needs_reconnect)


def mark(db: Session, user_id: str, reason: str) -> None:
    row = db.execute(select(FeedLinkState).where(FeedLinkState.user_id == user_id)).scalar_one_or_none()
    if row is None:
        db.add(FeedLinkState(user_id=user_id, needs_reconnect=True, reason=reason, marked_at=utcnow()))
    else:
        row.needs_reconnect, row.reason, row.marked_at = True, reason, utcnow()
    user = db.get(User, user_id)
    store = getattr(get_social_bridge(), "tokens", None)
    if user is not None and user.mastodon_account_id and callable(getattr(store, "delete", None)):
        try:
            store.delete(user.mastodon_account_id)  # stop using the dead token
        except Exception:  # noqa: BLE001
            log.warning("feed token could not be dropped for %s", user_id)
    db.flush()
    log.info("feed link needs reconnect user=%s reason=%s", user_id, reason)


def clear(db: Session, user_id: str) -> None:
    row = db.execute(select(FeedLinkState).where(FeedLinkState.user_id == user_id)).scalar_one_or_none()
    if row is not None and row.needs_reconnect:
        row.needs_reconnect = False
        db.flush()


def _answer(read_default: dict | None) -> Any:
    if read_default is not None:
        return read_default
    return JSONResponse(status_code=409, content={"detail": DETAIL, "code": "feed_reconnect", "feed_linked": False})


def guarded(read_default: dict | None = None) -> Callable:
    """Route decorator (under `@router.x`). A member marked for reconnecting never reaches the engine; an engine token
    refusal marks them and answers normally (so the mark is committed): `read_default` for reads (200,
    feed_linked false), else 409 `{"code": "feed_reconnect", "feed_linked": false}`."""
    def deco(fn: Callable) -> Callable:
        def _who(kw: dict[str, Any]) -> tuple[Session | None, str | None]:
            p = kw.get("p")
            return kw.get("db"), getattr(p, "user_id", None)

        if inspect.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def ainner(*a: Any, **kw: Any) -> Any:
                db, uid = _who(kw)
                if db is not None and uid and needs_reconnect(db, uid):
                    return _answer(read_default)
                try:
                    return await fn(*a, **kw)
                except Exception as exc:
                    reason = is_token_failure(exc)
                    if not (reason and db is not None and uid):
                        raise
                    mark(db, uid, reason)
                    return _answer(read_default)
            return ainner

        @functools.wraps(fn)
        def inner(*a: Any, **kw: Any) -> Any:
            db, uid = _who(kw)
            if db is not None and uid and needs_reconnect(db, uid):
                return _answer(read_default)
            try:
                return fn(*a, **kw)
            except Exception as exc:
                reason = is_token_failure(exc)
                if not (reason and db is not None and uid):
                    raise
                mark(db, uid, reason)
                return _answer(read_default)
        return inner
    return deco
