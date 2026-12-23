"""`POST /v1/chat/session`: the member's own chat-engine key for the Agora phone app, so Chats opens signed in with the
same Agora sign-in (no engine login screen). Answered only to the signed-in human member it belongs to, never cached,
never stored or logged here. Rate-limited per member."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from agora.core.bridge import get_chat_bridge
from agora.core.config import get_settings
from agora.core.models import User

from . import links

log = logging.getLogger(__name__)

NOT_READY = "Your chats are still being set up. Try again in a minute."
UNAVAILABLE = "Chats can't be opened in the app on this server yet."
UNREACHABLE = "Couldn't reach your chats right now. Try again in a moment."
TOO_MANY = "Too many tries. Wait a few minutes and try again."
LIMIT, WINDOW = 20, 3600


def _allowed(db: Session, user_id: str) -> bool:
    try:
        from agora.modules.moderation import api as moderation
    except ImportError:  # moderation module absent: no limit (dev stacks)
        return True
    return moderation.allow_action(db, user_id, "chat.session", LIMIT, WINDOW)


def _settle_signout(db: Session, user_id: str) -> None:
    try:
        from agora.modules.security import api as security
    except ImportError:
        return
    security.settle_chat_signout(db, user_id)


def realm_url() -> str:
    """The chat engine as the phone reaches it: AGORA_CHAT_PUBLIC_URL, else AGORA_ZULIP_URL."""
    return links.public_base() or get_settings().zulip_url.rstrip("/")


def mobile_session(db: Session, user_id: str) -> dict[str, Any]:
    user = db.get(User, user_id)
    if user is None or not user.zulip_user_id:
        raise HTTPException(409, NOT_READY)
    if not _allowed(db, user_id):
        raise HTTPException(429, TOO_MANY)
    fetch = getattr(get_chat_bridge(), "member_api_key", None)
    base = realm_url()
    if fetch is None or not base:
        raise HTTPException(503, UNAVAILABLE)
    try:
        _settle_signout(db, user_id)
        got = fetch(user.zulip_user_id)
    except Exception as exc:  # noqa: BLE001  (BridgeError, network): no key, no e-mail in the log
        status = getattr(exc, "status", None) or getattr(exc, "status_code", None)
        log.warning("chat session for %s failed (engine status %s)", user_id, status)
        raise HTTPException(503 if status == 503 else 502, UNAVAILABLE if status == 503 else UNREACHABLE) from None
    return {"realm_url": base, "email": got["email"], "user_id": int(got["user_id"]), "api_key": got["api_key"]}
