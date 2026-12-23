"""The member's own chat-engine API key, for the Agora phone app's Chats tab (one Agora sign-in, no second login).

The engine's JWT key fetch (`POST /api/v1/jwt/fetch_api_key`, Zulip 7.0+, feature level 160) answers a member's API
key for a short-lived HS256 token signed with a secret shared with the engine: `AGORA_CHAT_JWT_KEY` here, the realm's
entry in `JWT_AUTH_KEYS` on the engine (infra: SETTING_JWT_AUTH_KEYS + SECRETS_jwt_auth_key). The address in the token
is the account's delivery e-mail, read by id with the realm admin key, so a changed or plus-addressed e-mail still
resolves to the account Agora created. The key is returned to the member it belongs to and never stored or logged.
[UNVERIFIED live until the engine has JWT_AUTH_KEYS]
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any

import httpx
import jwt

from .http import BridgeError

log = logging.getLogger("agora.bridge.zulip")
TOKEN_TTL_SECONDS = 60


def jwt_key() -> str:
    return os.environ.get("AGORA_CHAT_JWT_KEY", "").strip()


class MemberKeys:
    """Needs `_call`, `_admin_client`, `_transport` and `base_url` from `ZulipBridge`."""

    def refuse_own_account(self, *addresses: str) -> None:
        """Agora's own chat accounts (the bridge bot and the organization administrator) are never a member's: handing
        out or rotating their key would give a phone the whole organization, or lock Agora out of it. It happens when
        AGORA_ZULIP_ADMIN_EMAIL is an address someone also joined Agora with, so that must be a dedicated address."""
        own = {a.strip().lower() for a in self.own_addresses if a}  # type: ignore[attr-defined]
        if own & {a.strip().lower() for a in addresses}:
            log.error("a member has the address of Agora's own chat account: use a dedicated address for that account")
            raise BridgeError("zulip member account", 409, "this address belongs to Agora's own chat account")

    def member_api_key(self, zulip_user_id: str) -> dict[str, Any]:
        """{email, api_key, user_id} for the chat account `zulip_user_id`. Raises BridgeError (503 when the shared
        key is not configured; the engine's status otherwise)."""
        key = jwt_key()
        if len(key) < 32:
            raise BridgeError("zulip member_api_key", 503, "AGORA_CHAT_JWT_KEY is not set (32+ characters)")
        uid = int(zulip_user_id)
        user = self._call("GET", f"/users/{uid}", client=self._admin_client).get("user") or {}  # type: ignore[attr-defined]
        email = str(user.get("delivery_email") or user.get("email") or "")
        if not email or not user.get("is_active", True):
            raise BridgeError("zulip member_api_key", 404, "chat account missing or deactivated")
        self.refuse_own_account(email, str(user.get("email") or ""))
        now = int(time.time())
        token = jwt.encode({"email": email, "iat": now, "exp": now + TOKEN_TTL_SECONDS}, key, algorithm="HS256")
        base, transport = self.base_url, self._transport  # type: ignore[attr-defined]
        with httpx.Client(base_url=f"{base}/api/v1", transport=transport, timeout=15.0) as anon:
            resp = anon.post("/jwt/fetch_api_key", data={"token": token, "include_profile": "true"})
        body: dict[str, Any] = resp.json() if resp.content else {}
        if resp.status_code >= 400 or body.get("result") != "success":
            raise BridgeError("zulip POST /jwt/fetch_api_key", resp.status_code, str(body.get("msg", ""))[:200])
        got = int((body.get("user") or {}).get("user_id", -1))
        if got != uid:  # the engine resolved the address to someone else: never hand that key out
            raise BridgeError("zulip member_api_key", 409, "engine answered for a different account")
        return {"email": str(body["email"]), "api_key": str(body["api_key"]), "user_id": uid}

    def member_signout_supported(self) -> bool:
        """Whether `end_user_sessions` can work at all here (it needs the shared JWT key)."""
        return len(jwt_key()) >= 32

    def end_user_sessions(self, zulip_user_id: str) -> dict[str, Any]:
        """End the member's chat sessions as far as the engine allows, unmodified: rotate THEIR OWN API key.

        The engine has no admin call to end another account's sessions or rotate its key, but it does answer a
        member's own key to Agora (`member_api_key`, JWT fetch) and accepts `POST /users/me/api_key/regenerate`
        authenticated as that member. Rotating the key makes every copy of it useless, which is what the phone app
        and any thief hold. A browser session already open on the engine keeps its cookie until it expires: members
        reach chat only through Agora's clients, and new sign-ins are stopped by the single sign-on logout.
        Returns {"rotated": True}; raises BridgeError (503 when the shared key is not configured).
        """
        got = self.member_api_key(zulip_user_id)
        with httpx.Client(base_url=f"{self.base_url}/api/v1", transport=self._transport, timeout=15.0,  # type: ignore[attr-defined]
                          auth=(got["email"], got["api_key"])) as as_member:
            resp = as_member.post("/users/me/api_key/regenerate")
        body: dict[str, Any] = resp.json() if resp.content else {}
        if resp.status_code >= 400 or body.get("result") != "success":
            raise BridgeError("zulip POST /users/me/api_key/regenerate", resp.status_code, str(body.get("msg", ""))[:200])
        return {"rotated": True}
