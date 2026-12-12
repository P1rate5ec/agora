"""Expired or revoked feed-engine tokens (Kimi M9, review M4). The member's token is per user and kept server-side.

Only a refusal of a call made WITH THAT MEMBER'S OWN token counts (the bridge raises `MemberTokenRejected`, flag
`member_token`): an admin-token, app-token or chat-engine refusal is never blamed on the member. A refusal is a
"strike" first: the bridge's `verify_member_token` is asked (False = confirmed dead), and without that check a second
consecutive refusal confirms it. Only a confirmed refusal (or no stored token at all) marks the link
`needs_reconnect` and drops the stored token; until then the member gets a "try again" answer (503) and keeps their
link. A successful call clears a strike. Once marked, no feed call is made for that member until they connect again
(`account.feed_linked` clears the mark); the API gives the "connect your feed" answer. Safety actions (delete your
post, unfollow, unlike, unrepost, unbookmark) say so explicitly and point to reporting as the way to get a post taken
down at once. A 5xx, a timeout or any other error is an engine outage and changes nothing.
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
from agora.core.ids import new_id, utcnow
from agora.core.models import User

from .models import FeedLinkState

log = logging.getLogger("agora.feed.reconnect")
DETAIL = "Your feed connection expired or was revoked. Connect your feed again (Settings > Connect your feed)."
SAFETY_DETAIL = ("Your feed connection expired or was revoked, so Agora cannot act on the feed for you right now. "
                 "Connect your feed again (Settings > Connect your feed) and try again. To have a post taken down "
                 "at once, report it: staff can remove it without your feed connection.")
RETRY_DETAIL = "The feed did not accept this request just now. Try again in a moment."
SUSPECT = "suspect"
_TOKEN_WORDS = ("token", "scope", "revoked", "expired")


def is_token_failure(exc: BaseException | None) -> str:
    """"token_rejected" (401) / "token_scope" (403 naming the token or scope) / "token_missing" if `exc` (or its cause) says the member's OWN token is no good, else ''."""
    seen = 0
    while exc is not None and seen < 4:
        if getattr(exc, "member_token", False):
            status = getattr(exc, "status", None)
            text = f"{getattr(exc, 'detail', '')} {exc}".lower()
            if status is None and "no user token stored" in text:
                return "token_missing"
            if status == 401:
                return "token_rejected"
            if status == 403 and any(w in text for w in _TOKEN_WORDS):
                return "token_scope"
        exc, seen = exc.__cause__, seen + 1
    return ""


def _row(db: Session, user_id: str) -> FeedLinkState | None:
    return db.execute(select(FeedLinkState).where(FeedLinkState.user_id == user_id)).scalar_one_or_none()


def needs_reconnect(db: Session, user_id: str) -> bool:
    row = _row(db, user_id)
    return bool(row and row.needs_reconnect)


def _upsert(db: Session, user_id: str, needs: bool, reason: str) -> None:
    """Insert or update the member's row in one statement (review L4: two concurrent refusals never 500)."""
    now = utcnow()
    values = {"id": new_id(), "user_id": user_id, "needs_reconnect": needs, "reason": reason, "marked_at": now,
              "created_at": now, "updated_at": now}
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert  # type: ignore[assignment]
    stmt = insert(FeedLinkState).values(**values)
    stmt = stmt.on_conflict_do_update(index_elements=[FeedLinkState.user_id], set_={
        "needs_reconnect": needs, "reason": reason, "marked_at": now, "updated_at": now})
    db.execute(stmt)
    db.expire_all()


def mark(db: Session, user_id: str, reason: str) -> None:
    """Confirmed: the member must connect again. The dead token is dropped."""
    _upsert(db, user_id, True, reason)
    user = db.get(User, user_id)
    store = getattr(get_social_bridge(), "tokens", None)
    if user is not None and user.mastodon_account_id and callable(getattr(store, "delete", None)):
        try:
            store.delete(user.mastodon_account_id)  # stop using the dead token
        except Exception:  # noqa: BLE001
            log.warning("feed token could not be dropped")
    db.flush()
    log.info("feed link needs reconnect reason=%s", reason)


def _verified_dead(db: Session, user_id: str) -> bool | None:
    verify = getattr(get_social_bridge(), "verify_member_token", None)
    user = db.get(User, user_id)
    if not callable(verify) or user is None or not user.mastodon_account_id:
        return None
    try:
        ok = verify(user.mastodon_account_id)
    except Exception:  # noqa: BLE001 - an outage tells nothing
        return None
    return None if ok is None else not ok


def strike(db: Session, user_id: str, reason: str) -> bool:
    """A member-token refusal. True when it is confirmed (now marked), False when it is only a first strike."""
    row = _row(db, user_id)
    if reason == "token_missing":
        mark(db, user_id, reason)
        return True
    dead = _verified_dead(db, user_id)
    if dead is False and reason == "token_rejected":
        return False  # the engine accepts the token: a one-off 401, keep the link (a scope refusal still counts)
    if dead or (row is not None and not row.needs_reconnect and row.reason == SUSPECT):
        mark(db, user_id, reason)
        return True
    _upsert(db, user_id, False, SUSPECT)
    return False


def clear(db: Session, user_id: str) -> None:
    row = _row(db, user_id)
    if row is not None and (row.needs_reconnect or row.reason == SUSPECT):
        row.needs_reconnect, row.reason = False, ""
        db.flush()


def _clear_strike(db: Session, user_id: str) -> None:
    row = _row(db, user_id)
    if row is not None and not row.needs_reconnect and row.reason == SUSPECT:
        row.reason = ""
        db.flush()


def _answer(read_default: dict | None, safety: bool) -> Any:
    if read_default is not None:
        return read_default
    detail = SAFETY_DETAIL if safety else DETAIL
    return JSONResponse(status_code=409, content={"detail": detail, "code": "feed_reconnect", "feed_linked": False})


def _retry() -> Any:
    return JSONResponse(status_code=503, content={"detail": RETRY_DETAIL, "code": "feed_retry"},
                        headers={"Retry-After": "5"})


def guarded(read_default: dict | None = None, *, safety: bool = False) -> Callable:
    """Route decorator (under `@router.x`). A member marked for reconnecting never reaches the engine; a confirmed
    refusal of their own token marks them and answers normally (so the mark is committed): `read_default` for reads
    (200, feed_linked false), else 409 `{"code": "feed_reconnect", "feed_linked": false}` (with a detail that names the
    report path for `safety` routes). A first, unconfirmed refusal answers 503 `{"code": "feed_retry"}`."""
    def deco(fn: Callable) -> Callable:
        def _who(kw: dict[str, Any]) -> tuple[Session | None, str | None]:
            p = kw.get("p")
            return kw.get("db"), getattr(p, "user_id", None)

        def _failed(db: Session | None, uid: str | None, exc: Exception) -> Any:
            reason = is_token_failure(exc)
            if not (reason and db is not None and uid):
                raise exc
            return _answer(read_default, safety) if strike(db, uid, reason) else _retry()

        if inspect.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def ainner(*a: Any, **kw: Any) -> Any:
                db, uid = _who(kw)
                if db is not None and uid and needs_reconnect(db, uid):
                    return _answer(read_default, safety)
                try:
                    out = await fn(*a, **kw)
                except Exception as exc:  # noqa: BLE001 - re-raised unless a member-token refusal
                    return _failed(db, uid, exc)
                if db is not None and uid:
                    _clear_strike(db, uid)
                return out
            return ainner

        @functools.wraps(fn)
        def inner(*a: Any, **kw: Any) -> Any:
            db, uid = _who(kw)
            if db is not None and uid and needs_reconnect(db, uid):
                return _answer(read_default, safety)
            try:
                out = fn(*a, **kw)
            except Exception as exc:  # noqa: BLE001 - re-raised unless a member-token refusal
                return _failed(db, uid, exc)
            if db is not None and uid:
                _clear_strike(db, uid)
            return out
        return inner
    return deco
