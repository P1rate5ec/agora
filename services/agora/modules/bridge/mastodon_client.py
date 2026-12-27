"""Real SocialBridge: Mastodon REST + admin API over httpx.

Auth model (see README): an admin token (scopes admin:read admin:write) suspends/approves/deletes accounts and reads;
everything done "as" a user (post, follow, timeline) uses that user's own OAuth token, kept in `TokenStore`. Users'
accounts are created by Mastodon at their first Keycloak sign-in; Agora gets their token through Mastodon's normal
OAuth consent (`authorize_url` + `link_account`, PKCE) with Agora's registered OAuth app (LIVE-002).
"""
from __future__ import annotations

import html
import logging
import os
import re
import secrets
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from agora.core.config import get_settings

from .http import BridgeError, MemberTokenRejected, error_detail, is_token_refusal
from .token_store import DbTokenStore, TokenStore

log = logging.getLogger("agora.bridge.mastodon")
_TAG = re.compile(r"<[^>]+>")
_BR = re.compile(r"<br\s*/?>|</p>", re.IGNORECASE)


def html_to_text(content: str) -> str:
    return html.unescape(_TAG.sub("", _BR.sub("\n", content or ""))).strip()


_MEDIA_TYPES = ("image", "gifv", "video", "audio")


def normalize_media(m: dict[str, Any]) -> dict[str, Any] | None:
    if m.get("type") not in _MEDIA_TYPES or not m.get("url"):
        return None
    return {"id": str(m.get("id", "")), "type": m["type"], "url": m["url"], "preview_url": m.get("preview_url") or m["url"],
            "description": m.get("description") or ""}


def normalize_status(s: dict[str, Any], *, viewer: bool = False, unwrap: bool = False) -> dict[str, Any]:
    """The engine's status as Agora's plain dict. `viewer=True` when it was read with the member's own token, so
    favourited/reblogged/bookmarked describe that member (else they are None: unknown). `unwrap=True` turns a repost
    into the original post plus `boosted_by_account_id` and `timeline_id` (the repost's own id, for paging)."""
    if unwrap and isinstance(s.get("reblog"), dict):
        inner = normalize_status(s["reblog"], viewer=viewer)
        inner["boosted_by_account_id"] = str((s.get("account") or {}).get("id", ""))
        inner["timeline_id"] = str(s["id"])
        return inner
    media = [x for x in (normalize_media(m) for m in s.get("media_attachments") or []) if x]

    def flag(k: str) -> bool | None:
        return bool(s.get(k)) if viewer else None

    return {"id": str(s["id"]), "account_id": str((s.get("account") or {}).get("id", "")), "text": html_to_text(s.get("content", "")),
            "created_at": s.get("created_at"), "replies": s.get("replies_count", 0), "reblogs": s.get("reblogs_count", 0),
            "favourites": s.get("favourites_count", 0), "url": s.get("url") or s.get("uri") or "",
            "visibility": s.get("visibility", "public"), "in_reply_to_id": _sid(s.get("in_reply_to_id")),
            "in_reply_to_account_id": _sid(s.get("in_reply_to_account_id")), "spoiler_text": s.get("spoiler_text") or "",
            "sensitive": bool(s.get("sensitive")), "media": media, "favourited": flag("favourited"),
            "reblogged": flag("reblogged"), "bookmarked": flag("bookmarked")}


def _sid(v: Any) -> str | None:
    return str(v) if v not in (None, "") else None


class PagedList(list):
    """A list of engine items plus the engine's own cursor for the next page (`next_max_id`, None at the end)."""

    next_max_id: str | None = None


class MastodonBridge:
    def __init__(self, base_url: str, admin_token: str, token_store: TokenStore, app_token: str | None = None,
                 transport: httpx.BaseTransport | None = None, *, public_url: str = "", oauth_client_id: str = "",
                 oauth_client_secret: str = "", oauth_scopes: str = "read write"):
        self.base_url = base_url.rstrip("/")
        self.public_url = (public_url or base_url).rstrip("/")  # what the member's browser opens
        self.oauth_client_id = oauth_client_id
        self.oauth_client_secret = oauth_client_secret
        self.oauth_scopes = oauth_scopes
        self.admin_token = admin_token
        self.app_token = app_token or admin_token  # unverified: registration needs an app token with write:accounts
        self.tokens = token_store
        self._client = httpx.Client(base_url=self.base_url, transport=transport, timeout=15.0)

    @classmethod
    def from_settings(cls) -> MastodonBridge:
        s = get_settings()
        return cls(s.mastodon_url, s.mastodon_admin_token, DbTokenStore(), app_token=os.environ.get("AGORA_MASTODON_APP_TOKEN"),
                   public_url=s.mastodon_public_url, oauth_client_id=s.mastodon_oauth_client_id,
                   oauth_client_secret=s.mastodon_oauth_client_secret, oauth_scopes=s.mastodon_oauth_scopes)

    def _call(self, method: str, path: str, token: str, *, data: dict | None = None, params: dict | None = None,
              headers: dict | None = None, ok_codes: tuple[int, ...] = ()) -> Any:
        h = {"Authorization": f"Bearer {token}", **(headers or {})}
        resp = self._client.request(method, path, data=data, params=params, headers=h)
        if resp.status_code >= 400 and resp.status_code not in ok_codes:
            raise self._err(f"mastodon {method} {path}", resp, token)
        return resp.json() if resp.content else {}

    def _err(self, what: str, resp: Any, token: str) -> BridgeError:
        """MemberTokenRejected only when a member's own token was refused (review M4), else a plain BridgeError."""
        detail = error_detail(resp)
        member = token not in (self.admin_token, self.app_token)
        cls = MemberTokenRejected if member and is_token_refusal(resp.status_code, detail) else BridgeError
        return cls(what, resp.status_code, detail)

    def verify_member_token(self, account_id: str) -> bool | None:
        """False when the engine refuses the member's own token on verify_credentials, True when it accepts it, None
        when that cannot be told (no token, outage)."""
        tok = self.tokens.get(account_id)
        if not tok:
            return None
        resp = self._client.get("/api/v1/accounts/verify_credentials", headers={"Authorization": f"Bearer {tok}"})
        return False if resp.status_code == 401 else (True if resp.status_code < 400 else None)

    def _user_token(self, account_id: str) -> str:
        tok = self.tokens.get(account_id)
        if not tok:
            raise MemberTokenRejected(f"mastodon: no user token stored for account {account_id}")
        return tok

    def _admin(self, method: str, path: str, **kw: Any) -> Any:
        return self._call(method, path, self.admin_token, **kw)

    # ---- linking a member's own account (created by Mastodon at their first SSO sign-in)
    def authorize_url(self, state: str, code_challenge: str, redirect_uri: str) -> str:
        if not self.oauth_client_id:
            raise BridgeError("mastodon authorize_url", detail="AGORA_MASTODON_OAUTH_CLIENT_ID is not set")
        q = urlencode({"client_id": self.oauth_client_id, "response_type": "code", "redirect_uri": redirect_uri,
                       "scope": self.oauth_scopes, "state": state, "code_challenge": code_challenge,
                       "code_challenge_method": "S256"})
        return f"{self.public_url}/oauth/authorize?{q}"

    def link_account(self, code: str, code_verifier: str, redirect_uri: str, expected_email: str | None = None) -> dict[str, Any]:
        resp = self._client.post("/oauth/token", data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri, "code_verifier": code_verifier,
            "client_id": self.oauth_client_id, "client_secret": self.oauth_client_secret, "scope": self.oauth_scopes})
        if resp.status_code >= 400:
            raise BridgeError("mastodon token exchange", resp.status_code, error_detail(resp))
        token = resp.json().get("access_token")
        if not token:
            raise BridgeError("mastodon token exchange", resp.status_code, "no access_token")
        me = self._call("GET", "/api/v1/accounts/verify_credentials", token)
        account_id = str(me["id"])
        email = None
        try:  # the account's e-mail (from Keycloak) proves whose account it is; only the admin API shows it
            email = self._admin("GET", f"/api/v1/admin/accounts/{account_id}", ok_codes=(403, 404)).get("email")
        except BridgeError:
            log.warning("could not read the e-mail of a mastodon account being linked")
        matches = bool(email) and (expected_email is None or email.strip().lower() == expected_email.strip().lower())
        if matches:
            self.tokens.set(account_id, token)
        else:  # someone else's account (or unprovable): keep nothing, revoke the token (best effort)
            self._client.post("/oauth/revoke", data={"token": token, "client_id": self.oauth_client_id,
                                                     "client_secret": self.oauth_client_secret})
        return {"account_id": account_id, "username": me.get("username", ""), "email": email, "email_matches": matches}

    def revoke_user_tokens(self, account_id: str) -> dict[str, Any]:
        """Revoke the feed token Agora holds for this member and forget it ("sign out everywhere").

        The engine has no admin call to end another account's sessions; what it does offer is `POST /oauth/revoke`
        for a token the holder of the OAuth client owns, and Agora is that holder: every feed token in this setup was
        minted for Agora, so revoking the stored one ends feed access from every Agora client. A session the member
        opened in the engine's own web UI (they never do: they only ever see Agora) is not covered.
        Returns {"revoked": bool, "forgotten": bool}; a stored token that the engine no longer knows counts as
        revoked (the point is that it stops working), so this is idempotent.
        """
        token = self.tokens.get(account_id)
        if not token:
            return {"revoked": False, "forgotten": False}
        resp = self._client.post("/oauth/revoke", data={"token": token, "client_id": self.oauth_client_id,
                                                        "client_secret": self.oauth_client_secret})
        if resp.status_code >= 400 and resp.status_code not in (401, 403, 404):
            raise BridgeError("mastodon POST /oauth/revoke", resp.status_code, error_detail(resp))
        self.tokens.delete(account_id)  # the next action asks the member to connect their feed again
        return {"revoked": True, "forgotten": True}

    # ---- accounts
    def create_account(self, username: str, email: str, display_name: str) -> str:
        """Deprecated: API sign-up is closed on the real stack (OMNIAUTH_ONLY=true, LIVE-002). Not used to provision."""
        reg = self._call("POST", "/api/v1/accounts", self.app_token, ok_codes=(422,), data={
            "username": username, "email": email, "password": secrets.token_urlsafe(32), "agreement": "true", "locale": "en",
            "reason": "Agora account"})
        if "access_token" not in reg:
            # Retry-safe: an earlier attempt may have created it. Look it up.
            found = self._call("GET", "/api/v1/accounts/lookup", self.admin_token, params={"acct": username}, ok_codes=(404,))
            if found.get("id"):
                return str(found["id"])
            raise BridgeError("mastodon create_account", 422, str(reg.get("error", ""))[:200])
        token = reg["access_token"]
        me = self._call("GET", "/api/v1/accounts/verify_credentials", token)
        account_id = str(me["id"])
        self.tokens.set(account_id, token)
        try:  # approve if the instance requires approval; unverified; a failure here is not fatal
            self._admin("POST", f"/api/v1/admin/accounts/{account_id}/approve", ok_codes=(403, 404, 422))
        except BridgeError:
            log.warning("could not approve mastodon account")
        if display_name:
            self.update_profile(account_id, {"display_name": display_name})
        return account_id

    def update_profile(self, account_id: str, fields: dict[str, Any]) -> None:
        allowed = {k: v for k, v in fields.items() if k in ("display_name", "note", "locked", "bot", "discoverable")}
        if "bio" in fields:
            allowed["note"] = fields["bio"]
        # Profile metadata (max 4 on stock Mastodon): [{"name", "value"}] -> fields_attributes[i][name|value]
        # A blank {"name": "", "value": ""} entry is sent too: the engine drops blank pairs and replaces its list with
        # what is sent, which is how a field made private is cleared (audit N13).
        for i, f in enumerate((fields.get("fields") or [])[:4]):
            if isinstance(f, dict) and "name" in f:
                allowed[f"fields_attributes[{i}][name]"] = str(f["name"])[:255]
                allowed[f"fields_attributes[{i}][value]"] = str(f.get("value", ""))[:255]
        if allowed:
            self._call("PATCH", "/api/v1/accounts/update_credentials", self._user_token(account_id),
                       data={k: (str(v).lower() if isinstance(v, bool) else v) for k, v in allowed.items()})

    def suspend_account(self, account_id: str) -> None:
        self._admin("POST", f"/api/v1/admin/accounts/{account_id}/action", data={"type": "suspend"})

    def unsuspend_account(self, account_id: str) -> None:
        self._admin("POST", f"/api/v1/admin/accounts/{account_id}/unsuspend", ok_codes=(403,))

    def delete_account(self, account_id: str) -> None:
        # Mastodon only deletes data of a suspended account.
        self.suspend_account(account_id)
        self._admin("DELETE", f"/api/v1/admin/accounts/{account_id}", ok_codes=(404,))
        self.tokens.delete(account_id)

    # ---- statuses and graph (as the user)
    def post_status(self, account_id: str, text: str, visibility: str = "public", in_reply_to: str | None = None) -> str:
        data: dict[str, Any] = {"status": text, "visibility": visibility}
        if in_reply_to:
            data["in_reply_to_id"] = in_reply_to
        out = self._call("POST", "/api/v1/statuses", self._user_token(account_id), data=data,
                         headers={"Idempotency-Key": secrets.token_hex(16)})
        return str(out["id"])

    def follow(self, account_id: str, target_account_id: str) -> None:
        self._call("POST", f"/api/v1/accounts/{target_account_id}/follow", self._user_token(account_id))

    def unfollow(self, account_id: str, target_account_id: str) -> None:
        self._call("POST", f"/api/v1/accounts/{target_account_id}/unfollow", self._user_token(account_id))

    def block(self, account_id: str, target_account_id: str) -> None:
        self._call("POST", f"/api/v1/accounts/{target_account_id}/block", self._user_token(account_id))

    def unblock(self, account_id: str, target_account_id: str) -> None:
        self._call("POST", f"/api/v1/accounts/{target_account_id}/unblock", self._user_token(account_id))

    # Optional safety calls (callers use getattr). UNVERIFIED against a live engine: endpoints per Mastodon docs 4.x.
    def mute(self, account_id: str, target_account_id: str) -> None:
        self._call("POST", f"/api/v1/accounts/{target_account_id}/mute", self._user_token(account_id))

    def unmute(self, account_id: str, target_account_id: str) -> None:
        self._call("POST", f"/api/v1/accounts/{target_account_id}/unmute", self._user_token(account_id))

    FILTER_PREFIX = "Agora muted: "

    def set_filters(self, account_id: str, words: list[dict[str, Any]]) -> None:
        """Replace the Agora-managed filters with one filter per muted phrase ({"phrase", "expires_in": seconds|None}).
        Filters the member made themselves in the engine are left alone (matched by title prefix)."""
        tok = self._user_token(account_id)
        for f in self._call("GET", "/api/v2/filters", tok) or []:
            if str(f.get("title", "")).startswith(self.FILTER_PREFIX):
                self._call("DELETE", f"/api/v2/filters/{f['id']}", tok, ok_codes=(404,))
        for w in words:
            data: dict[str, Any] = {"title": (self.FILTER_PREFIX + w["phrase"])[:100], "filter_action": "hide",
                                    "context[]": ["home", "public", "thread", "notifications"],
                                    "keywords_attributes[][keyword]": w["phrase"], "keywords_attributes[][whole_word]": "true"}
            if w.get("expires_in"):
                data["expires_in"] = int(w["expires_in"])
            self._call("POST", "/api/v2/filters", tok, data=data)

    def delete_status(self, status_id: str, account_id: str | None = None) -> None:
        tok =self.tokens.get(account_id) if account_id else None
        if tok:  # the author's own token: the only status delete the engine offers (verified live, LIVE-0xx)
            self._call("DELETE", f"/api/v1/statuses/{status_id}", tok, ok_codes=(404,))
        else:  # UNVERIFIED: Mastodon only lets the author delete; admins act via reports. Kept best-effort.
            self._admin("DELETE", f"/api/v1/statuses/{status_id}", ok_codes=(404,))

    def following(self, account_id: str) -> list[str]:
        """Every account the member follows. The engine caps a page at 80, so the Link: rel="next" pages are followed."""
        out = self._pages(f"/api/v1/accounts/{account_id}/following", self._user_token(account_id), {"limit": 80})
        return [str(a["id"]) for a in out]

    def home_timeline(self, account_id: str, limit: int = 40, max_id: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": min(limit, 40)}
        if max_id:
            params["max_id"] = max_id
        return [normalize_status(s, viewer=True, unwrap=True)
                for s in self._call("GET", "/api/v1/timelines/home", self._user_token(account_id), params=params)]

    def _reader_token(self, as_account: str | None) -> str:
        """The member's own token when Agora holds it, else the bridge admin's. Member-triggered reads go out on the
        member's token: the engine rate-limits per token and per account, so reads on the one admin token would share a
        single budget across every member (2026-12-11 walks: 429s on the admin token)."""
        return (self.tokens.get(as_account) if as_account else None) or self.admin_token

    def _seen_by(self, as_account: str | None, status: dict[str, Any]) -> bool:
        """A member without a stored token is read for on the admin's: then only what anyone may see comes back, never
        a post that only the admin's own account was sent."""
        own = as_account is None or bool(self.tokens.get(as_account))
        return own or status.get("visibility", "public") in ("public", "unlisted")

    def public_timeline(self, limit: int = 40, max_id: str | None = None,
                        as_account: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": min(limit, 40), "local": "true"}
        if max_id:
            params["max_id"] = max_id
        # The stack sets DISALLOW_UNAUTHENTICATED_API_ACCESS=true, so an app (client-credentials) token gets 401 on
        # reads; the bridge reads as its admin user. Verified against a live Mastodon 4.7.3.
        return [normalize_status(s, unwrap=True) for s in self._call("GET", "/api/v1/timelines/public", self._reader_token(as_account), params=params)]

    def get_status(self, status_id: str, as_account: str | None = None) -> dict[str, Any] | None:
        out = self._call("GET", f"/api/v1/statuses/{status_id}", self._reader_token(as_account), ok_codes=(404,))
        return normalize_status(out) if out.get("id") and self._seen_by(as_account, out) else None

    def search_statuses(self, query: str, limit: int = 20, account_id: str | None = None) -> list[dict[str, Any]]:
        """GET /api/v2/search?type=statuses, as the member when their token is stored, else as the bridge admin.
        Without the engine's full-text index, search only covers statuses the searching account wrote or interacted
        with. Each result carries "visibility" so callers can keep public statuses only."""
        out = self._call("GET", "/api/v2/search", self._reader_token(account_id), params={
            "q": query, "type": "statuses", "limit": max(1, min(limit, 40)), "resolve": "false"})
        return [{**normalize_status(s), "visibility": s.get("visibility", "public")} for s in (out or {}).get("statuses", []) if self._seen_by(account_id, s)]

    def notifications(self, account_id: str, since_id: str | None = None, types: tuple[str, ...] = ("follow", "mention"),
                      limit: int = 30) -> list[dict[str, Any]]:
        """The member's own notifications (their token), newest first, newer than `since_id`. Each:
        {"id", "type", "created_at", "account_id", "acct", "status_id"|None, "text", "url"}."""
        params: list[tuple[str, Any]] = [("limit", min(limit, 80))] + [("types[]", t) for t in types]
        if since_id:
            params.append(("since_id", since_id))
        out = []
        for n in self._call("GET", "/api/v1/notifications", self._user_token(account_id), params=params):
            acc, st = n.get("account") or {}, n.get("status") or {}
            out.append({"id": str(n["id"]), "type": n.get("type", ""), "created_at": n.get("created_at"),
                        "account_id": str(acc.get("id", "")), "acct": acc.get("acct", ""),
                        "status_id": str(st["id"]) if st.get("id") else None,
                        "text": html_to_text(st.get("content", "")) if st else "", "url": st.get("url") or ""})
        return out

    # ---- interactions as the member (their own token, so the engine enforces who may see and act on what).
    # Endpoints per the engine's 4.x REST docs; verified live on the test server (see feed/README.md).
    def status_as(self, account_id: str, status_id: str) -> dict[str, Any] | None:
        out = self._call("GET", f"/api/v1/statuses/{status_id}", self._user_token(account_id), ok_codes=(404,))
        return normalize_status(out, viewer=True) if out.get("id") else None

    def statuses_as(self, account_id: str, status_ids: list[str]) -> list[dict[str, Any]]:
        """Several statuses at once, with this member's favourited/reblogged/bookmarked state (engine 4.3+)."""
        if not status_ids:
            return []
        params = [("id[]", i) for i in status_ids[:40]]
        out = self._call("GET", "/api/v1/statuses", self._user_token(account_id), params=params)  # type: ignore[arg-type]
        return [normalize_status(s, viewer=True) for s in out or []]

    def context(self, account_id: str, status_id: str) -> dict[str, list[dict[str, Any]]]:
        out = self._call("GET", f"/api/v1/statuses/{status_id}/context", self._user_token(account_id), ok_codes=(404,)) or {}
        return {k: [normalize_status(s, viewer=True) for s in out.get(k) or []] for k in ("ancestors", "descendants")}

    def _toggle(self, account_id: str, status_id: str, verb: str, on: bool, data: dict | None = None) -> dict[str, Any]:
        path = f"/api/v1/statuses/{status_id}/{verb if on else 'un' + verb}"
        out = self._call("POST", path, self._user_token(account_id), data=data if on else None)
        if verb == "reblog" and on and isinstance(out.get("reblog"), dict):
            out = out["reblog"]  # the engine returns the new repost wrapping the original
        return normalize_status(out, viewer=True)

    def favourite(self, account_id: str, status_id: str, on: bool = True) -> dict[str, Any]:
        return self._toggle(account_id, status_id, "favourite", on)

    def reblog(self, account_id: str, status_id: str, on: bool = True, visibility: str = "public") -> dict[str, Any]:
        return self._toggle(account_id, status_id, "reblog", on, {"visibility": visibility})

    def bookmark(self, account_id: str, status_id: str, on: bool = True) -> dict[str, Any]:
        return self._toggle(account_id, status_id, "bookmark", on)

    def bookmarks(self, account_id: str, limit: int = 40, max_id: str | None = None) -> list[dict[str, Any]]:
        """One page of the member's bookmarks. The engine pages by its own bookmark id, sent only in the Link header:
        the answer is a list that also carries `next_max_id` (that id, None on the last page). Pass it back as max_id."""
        params: dict[str, Any] = {"limit": min(limit, 40)}
        if max_id:
            params["max_id"] = max_id
        tok = self._user_token(account_id)
        resp = self._client.get("/api/v1/bookmarks", params=params, headers={"Authorization": f"Bearer {tok}"})
        if resp.status_code >= 400:
            raise self._err("mastodon GET /api/v1/bookmarks", resp, tok)
        page = PagedList(normalize_status(s, viewer=True) for s in (resp.json() or []))
        nxt = resp.links.get("next", {}).get("url")
        page.next_max_id = (parse_qs(urlsplit(nxt).query).get("max_id") or [None])[0] if nxt else None
        return page

    def upload_media(self, account_id: str, data: bytes, filename: str, mime: str, description: str) -> dict[str, Any]:
        """Upload one attachment (already stripped of metadata by the caller) with its ALT text."""
        tok = self._user_token(account_id)
        resp = self._client.post("/api/v2/media", headers={"Authorization": f"Bearer {tok}"},
                                 files={"file": (filename, data, mime)}, data={"description": description})
        if resp.status_code >= 400:
            raise self._err("mastodon POST /api/v2/media", resp, tok)
        out = resp.json()
        return {"id": str(out["id"]), "type": out.get("type", "image"), "url": out.get("url"),
                "preview_url": out.get("preview_url") or out.get("url"), "description": out.get("description") or description,
                "processing": resp.status_code == 202 or not out.get("url")}

    def post_rich(self, account_id: str, text: str, visibility: str = "public", in_reply_to: str | None = None,
                  media_ids: list[str] | None = None, spoiler_text: str = "", sensitive: bool = False) -> str:
        data: dict[str, Any] = {"status": text, "visibility": visibility}
        if in_reply_to:
            data["in_reply_to_id"] = in_reply_to
        if spoiler_text:
            data["spoiler_text"] = spoiler_text
        if sensitive or spoiler_text:
            data["sensitive"] = "true"
        if media_ids:
            data["media_ids[]"] = list(media_ids)
        tok = self._user_token(account_id)
        h = {"Authorization": f"Bearer {tok}", "Idempotency-Key": secrets.token_hex(16)}
        resp = self._client.post("/api/v1/statuses", headers=h, data=data)
        if resp.status_code >= 400:
            raise self._err("mastodon POST /api/v1/statuses", resp, tok)
        return str(resp.json()["id"])

    # ---- feed safety (third-pass N1/N8). Additive; callers use getattr. UNVERIFIED against a live engine: endpoints
    # per the Mastodon 4.x API docs (admin/accounts v2, accounts/:id/followers, accounts/:id/remove_from_followers).
    def _pages(self, path: str, token: str, params: dict[str, Any], max_pages: int = 50) -> list[dict[str, Any]]:
        """GET every page of a list endpoint, following the Link: rel="next" header."""
        out: list[dict[str, Any]] = []
        url: str | None = path
        for _ in range(max_pages):
            if not url:
                break
            resp = self._client.get(url, params=params if url == path else None, headers={"Authorization": f"Bearer {token}"})
            if resp.status_code >= 400:
                raise self._err(f"mastodon GET {path}", resp, token)
            out.extend(resp.json() or [])
            nxt = resp.links.get("next", {}).get("url")
            # Only the path and query of the next link are used, always against base_url: the token never goes to
            # whatever host the engine names in its Link header.
            url = self._same_host(nxt) if nxt else None
        return out

    @staticmethod
    def _same_host(link: str) -> str | None:
        """Path and query of a next link. One leading slash: "//other.example/x" would name a host of its own."""
        parts = urlsplit(link)
        if not parts.path.strip("/"):
            return None
        return "/" + parts.path.lstrip("/") + (f"?{parts.query}" if parts.query else "")

    @staticmethod
    def _admin_account(a: dict[str, Any]) -> dict[str, Any]:
        role = a.get("role") or {}
        return {"id": str(a.get("id", "")), "username": str(a.get("username", "")), "email": str(a.get("email") or ""),
                "suspended": bool(a.get("suspended")), "role_id": str(role.get("id", "")) if role else ""}

    def find_accounts(self, email: str | None = None, username: str | None = None) -> list[dict[str, Any]]:
        """Local accounts whose e-mail (or username) is EXACTLY the given one (the admin filter matches prefixes, so the
        result is filtered here). Finds accounts the member never linked to Agora (ban, erasure)."""
        params: dict[str, Any] = {"origin": "local", "limit": 200}
        if email:
            params["email"] = email
        if username:
            params["username"] = username
        if not (email or username):
            return []
        rows = [self._admin_account(a) for a in self._pages("/api/v2/admin/accounts", self.admin_token, params, max_pages=5)]
        return [r for r in rows if (not email or r["email"].strip().lower() == email.strip().lower())
                and (not username or r["username"].lower() == username.lower())]

    def list_accounts(self, staff_only: bool = False) -> list[dict[str, Any]]:
        """Every local, not suspended account ({id, username, email, suspended, role_id}); staff_only: moderators,
        admins and owners (permissions=staff)."""
        params: dict[str, Any] = {"origin": "local", "status": "active", "limit": 200}
        if staff_only:
            params["permissions"] = "staff"
        return [self._admin_account(a) for a in self._pages("/api/v2/admin/accounts", self.admin_token, params)]

    def followers(self, account_id: str) -> list[str]:
        """Account ids following `account_id` (the member's own token, every page)."""
        rows = self._pages(f"/api/v1/accounts/{account_id}/followers", self._user_token(account_id), {"limit": 80})
        return [str(a["id"]) for a in rows if a.get("id")]

    def remove_from_followers(self, account_id: str, follower_account_id: str) -> None:
        self._call("POST", f"/api/v1/accounts/{follower_account_id}/remove_from_followers", self._user_token(account_id))

    # ---- notification policy (Mastodon 4.3+, PATCH /api/v2/notifications/policy; review safety #1, additive) --------
    def set_notification_policy(self, account_id: str, policy: dict[str, str]) -> dict[str, Any]:
        """Set the member's own notification policy (member token; scope write:notifications, covered by "write").
        Keys: for_not_following, for_not_followers, for_new_accounts, for_private_mentions, for_limited_accounts;
        values accept | filter | drop. Returns the engine's policy as stored."""
        return self._call("PATCH", "/api/v2/notifications/policy", self._user_token(account_id), data=dict(policy))
