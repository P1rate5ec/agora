"""Anti-phishing checks for the "Connect your AI" consent screen (audit N17).

Anyone can register an OAuth client (RFC 7591) or publish a client metadata document, so the name an app gives is a
claim, not an identity. The consent screen therefore shows the app's real identity (a verified domain for metadata
document clients, "unverified" for self-registered ones), where the member is sent back to, and warnings; a client may
not call itself Agora; names are cleaned of control and direction-override characters. Approval is never automatic.
"""
from __future__ import annotations

import unicodedata
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import OAuthClient, OAuthGrant
from .redirects import is_loopback, is_native


def clean_client_name(value: object) -> str:
    """Printable, single-line, at most 80 characters (no control or bidi characters that could disguise the name)."""
    text = "".join(ch for ch in str(value or "") if ch.isprintable() and ch not in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
    return " ".join(text.split())[:80]


# Letters of other alphabets that look like the Latin ones in "Agora" (Cyrillic, Greek), after NFKD folding.
_LOOKALIKES = str.maketrans({**dict(zip("0@41|!", "oaaiil", strict=True)), **dict.fromkeys("\u0430\u03b1\u0251\u15c5\u13aa", "a"),
                             **dict.fromkeys("\u043e\u03bf\u03c3\u0585\u06f5\u0665\u03b8", "o"), **dict.fromkeys("\u0433\u0280\u13a1\u1d26", "r"),
                             **dict.fromkeys("\u0261\u0581\u13c0\u050d", "g"), "9": "g"})


def impersonates_agora(name: str) -> bool:
    """A client may not present itself as Agora (anti-phishing, audit N17): letters only, look-alikes folded."""
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", name) if not unicodedata.combining(ch))
    folded = "".join(ch for ch in plain.translate(_LOOKALIKES).lower().translate(_LOOKALIKES) if ch.isalpha())
    return "agora" in folded


def warnings_for(db: Session, client: OAuthClient, redirect_host: str, owner_id: str | None, redirect_uri: str = "") -> list[dict]:
    """What the consent screen must say before the member decides (audit N17: consent phishing)."""
    out: list[dict] = []
    client_host = urlparse(client.client_id).hostname if client.kind == "cimd" else None
    if is_native(redirect_uri) or is_loopback(redirect_host):
        out.append({"code": "local_app", "text": "After you choose you go back to an app on this device. Only continue if "
                    "you just started connecting it here."})
    if client.kind != "cimd":
        out.append({"code": "unverified", "text": "This app registered itself. Agora cannot confirm who made it or that "
                    "its name is true. Only continue if you started connecting it yourself just now."})
    if client_host and redirect_host and not out and redirect_host != client_host and not redirect_host.endswith("." + client_host):
        out.append({"code": "redirect_mismatch", "text": f"After you choose you go to {redirect_host}, not to {client_host}, "
                    "the site that identifies this app."})
    if owner_id and db.execute(select(OAuthGrant.id).where(OAuthGrant.owner_id == owner_id,
                                                         OAuthGrant.client_id == client.client_id)).first() is None:
        out.append({"code": "new_app", "text": "You have not connected this app before."})
    return out
