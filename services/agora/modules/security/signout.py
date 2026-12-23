""""Sign out everywhere" (third-pass audit N6): cut off every credential a thief could still hold.

What one call does, in the caller's transaction (database only, so it is all-or-nothing):
- revokes every "Connect your AI" grant and agent token (byoagent.api.revoke_credentials_for_owner);
- deletes every push registration (notifications.api.forget_push_devices);
- queues, on the side-effect outbox, the Keycloak "log out all sessions" call (ends web, phone and engine single
  sign-on sessions and their refresh tokens) and, where the engine bridge offers it, ending the member's chat and
  feed engine sessions. Outbox rows run right after commit and are retried with backoff until they succeed, so a
  Keycloak outage never leaves the local revocations undone and the logout still happens once Keycloak is back.
- publishes security.session_ended {scope: "all"} for any other subscriber.

What the engines allow, with no change to them (each reported as it really is, never claimed):
- chat: the engine has no admin call to end another account's sessions, but it answers a member's own API key to
  Agora and accepts a key rotation authenticated as that member, so `end_user_sessions` rotates the key every Agora
  client and any thief holds. It needs the shared JWT key (`AGORA_CHAT_JWT_KEY`): without it the answer says
  "not_configured" instead of pretending. A browser session already open against the engine keeps its cookie until
  it expires; members reach chat only through Agora's clients, and new sign-ins stop at the single sign-on logout.
- feed: every feed token in this setup was minted for Agora's own OAuth client, so `revoke_user_tokens` revokes the
  stored token at the engine and forgets it. A session the member opened in the engine's own web UI is not covered.
`result()["message"]` and `result()["still_open"]` say exactly this in plain words, for the member to be shown.
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events, sideeffects
from agora.core.bridge import get_chat_bridge, get_social_bridge
from agora.core.ids import new_id, utcnow
from agora.core.models import User

from . import keycloak

log = logging.getLogger("agora.security.signout")
LOGOUT_KIND = "security.keycloak_logout_all"
ENGINE_KIND = "security.engine_signout"
CHAT_METHOD, FEED_METHOD = "end_user_sessions", "revoke_user_tokens"  # optional bridge capabilities


# What the member is told for each outcome. Never names the chat or feed engine.
ENGINE_WORDS = {
    ("chat", "queued"): "Chat is being signed out on your other devices.",
    ("chat", "not_configured"): "Chat on a device that is already signed in may keep working until this server is "
                               "set up to end it; sign out on that device too if you can.",
    ("chat", "not_supported"): "Chat on a device that is already signed in may keep working for now.",
    ("feed", "queued"): "Your feed is being signed out on your other devices.",
    ("feed", "not_supported"): "Your feed on a device that is already signed in may keep working for now.",
}


def _engine_state(target: str) -> str:
    """"queued" when the engine can really be signed out, else why not."""
    bridge = get_chat_bridge() if target == "chat" else get_social_bridge()
    fn = getattr(bridge, CHAT_METHOD if target == "chat" else FEED_METHOD, None)
    if not callable(fn):
        return "not_supported"
    ready = getattr(bridge, "member_signout_supported", None)
    if callable(ready) and not ready():
        return "not_configured"
    return "queued"


def _local(db: Session, user_id: str) -> dict[str, int]:
    from agora.modules.byoagent import api as byoagent
    from agora.modules.notifications import api as notifications

    out = dict(byoagent.revoke_credentials_for_owner(db, user_id))
    out["push_devices"] = notifications.forget_push_devices(db, user_id)
    return out


def sign_out_everywhere(db: Session, user_id: str, sub: str | None) -> dict[str, Any]:
    """`sub` is the Keycloak subject (None for dev users without one when Keycloak is configured)."""
    ended: int | None = None
    if sub:
        try:  # read only, for the count shown to the member; the logout itself goes through the outbox
            ended = len(keycloak.get_admin().list_sessions(sub))
        except keycloak.KeycloakUnavailable:
            log.warning("sign out everywhere: session count unavailable; logout queued")
        sideeffects.enqueue(db, LOGOUT_KIND, {"user_id": user_id, "sub": sub}, key=f"{LOGOUT_KIND}:{user_id}:{new_id()}")
    revoked = _local(db, user_id)
    user = db.get(User, user_id)
    engines: dict[str, str] = {}
    for target, engine_id in (("chat", user.zulip_user_id if user else None),
                              ("feed", user.mastodon_account_id if user else None)):
        state = "no_account" if not engine_id else _engine_state(target)
        if state == "queued":
            sideeffects.enqueue(db, ENGINE_KIND, {"user_id": user_id, "target": target},
                                key=f"{ENGINE_KIND}:{user_id}:{target}:{new_id()}")
        engines[target] = state
    events.publish(db, "security.session_ended", {"user_id": user_id, "scope": "all"})
    out = {"ended": ended, "sign_in": "queued" if sub else "no_sign_in_account", "revoked": revoked, **engines}
    return {**out, **member_words(engines)}


def member_words(engines: dict[str, str]) -> dict[str, Any]:
    """What to show the member: one summary line, plus every part that is NOT over yet, in plain words. An honest
    answer even when an engine cannot be signed out, so nobody is told "everything ended" when it did not."""
    open_parts = [ENGINE_WORDS[(t, st)] for t, st in engines.items() if (t, st) in ENGINE_WORDS and st != "queued"]
    if open_parts:
        message = ("Signed out on this device, and your sign-in, saved agent connections and push notifications were "
                   "ended everywhere. Not everything could be ended yet:")
    else:
        message = "Signed out everywhere. Sign in again to keep using Agora."
    return {"message": message, "still_open": open_parts, "complete": not open_parts}


@sideeffects.handler(LOGOUT_KIND)
def _logout_all(db: Session, payload: dict[str, Any]) -> None:
    keycloak.get_admin().logout_all(str(payload["sub"]))  # idempotent; raises KeycloakUnavailable -> retried


def settle_chat_signout(db: Session, user_id: str) -> None:
    """Before a member gets a chat key: finish a "sign out everywhere" that is still waiting for the chat engine.
    Run later by the outbox it would end the key handed out now, that is the member's new sign-in. Raises what the
    engine raises: no key is given while the old one cannot be ended."""
    q = select(sideeffects.SideEffect).where(
        sideeffects.SideEffect.kind == ENGINE_KIND, sideeffects.SideEffect.status == "pending",
        sideeffects.SideEffect.key.startswith(f"{ENGINE_KIND}:{user_id}:chat:", autoescape=True))
    if db.get_bind().dialect.name == "postgresql":
        q = q.with_for_update()  # the worker may be running it: wait, then it is no longer pending
    rows = db.scalars(q).all()
    if not rows:
        return
    _engine_signout(db, dict(rows[0].payload or {}))
    for row in rows:
        row.status, row.done_at, row.last_error = "done", utcnow(), ""
    db.flush()


@sideeffects.handler(ENGINE_KIND)
def _engine_signout(db: Session, payload: dict[str, Any]) -> None:
    user = db.get(User, str(payload["user_id"]))
    if user is None:
        return
    if payload.get("target") == "chat" and user.zulip_user_id:
        fn = getattr(get_chat_bridge(), CHAT_METHOD, None)
        if callable(fn):
            fn(user.zulip_user_id)
    elif payload.get("target") == "feed" and user.mastodon_account_id:
        fn = getattr(get_social_bridge(), FEED_METHOD, None)
        if callable(fn):
            fn(user.mastodon_account_id)
