"""Small shared HTTP helpers for the Zulip and Mastodon clients."""
from __future__ import annotations

from typing import Any


class BridgeError(RuntimeError):
    """A Zulip or Mastodon call failed. Never carries credentials or message bodies."""

    def __init__(self, what: str, status: int | None = None, detail: str = ""):
        super().__init__(f"{what} failed" + (f" ({status})" if status else "") + (f": {detail}" if detail else ""))
        self.status = status
        self.detail = detail


class MemberTokenRejected(BridgeError):
    """The engine refused a call made with ONE MEMBER'S OWN token (401, or 403 naming the token or its scope), or
    that member has no stored token. Only this may send that member back to "connect your feed" (review M4): an
    admin-token, app-token or chat-engine refusal is never the member's fault."""

    member_token = True


_TOKEN_WORDS = ("token", "scope", "revoked", "expired")


def is_token_refusal(status: int | None, detail: str) -> bool:
    return status == 401 or (status == 403 and any(w in (detail or "").lower() for w in _TOKEN_WORDS))


def error_detail(resp: Any) -> str:
    try:
        body = resp.json()
        return str(body.get("msg") or body.get("error") or "")[:200]
    except Exception:  # noqa: BLE001
        return ""
