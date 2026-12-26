"""Where an AI app may send the member back to after sign-in.

Accepted: https URLs; http on the member's own machine (loopback, any port: RFC 8252 section 7.3); and the private-use
links of a short list of known desktop apps (RFC 8252 section 7.1). Everything is compared exactly with what the app
registered, except the port of a loopback URL. Any other scheme (javascript:, data:, unknown apps) is refused.

Several programs on one device can claim the same private-use link, so the consent screen says the member goes back
to an app on this device, and the code in the link is useless without the PKCE secret of the app that started.
"""
from __future__ import annotations

import re
from ipaddress import ip_address
from urllib.parse import ParseResult, urlparse

# scheme -> the host part its sign-in links use (None: any extension id)
NATIVE_APPS: dict[str, str | None] = {"cursor": "anysphere.cursor-mcp", "vscode": None, "vscode-insiders": None}
_CLEAN = re.compile(r"[\x21-\x7e]{1,1000}\Z")
_EXTENSION = re.compile(r"[a-z0-9-]+\.[a-z0-9-]+\Z")


def is_loopback(host: str | None) -> bool:
    if host == "localhost":
        return True
    try:
        return bool(host) and ip_address(host).is_loopback  # type: ignore[arg-type]
    except ValueError:
        return False


def _parse(uri: str) -> ParseResult | None:
    if not isinstance(uri, str) or not _CLEAN.match(uri) or "\\" in uri:
        return None
    try:
        u = urlparse(uri)
        u.port  # noqa: B018 - raises on a bad port
    except ValueError:
        return None
    return u


def is_native(uri: str) -> bool:
    """A private-use link of an app on this device (cursor://, vscode://)."""
    u = _parse(uri)
    return u is not None and u.scheme in NATIVE_APPS


def valid_redirect(uri: str) -> bool:
    u = _parse(uri)
    if u is None or u.fragment or "#" in uri or not u.hostname or u.username is not None or u.password is not None:
        return False
    if u.scheme in NATIVE_APPS:
        want = NATIVE_APPS[u.scheme]
        ok = u.hostname == want if want else bool(_EXTENSION.match(u.hostname))
        return ok and u.port is None and u.path not in ("", "/")
    return u.scheme == "https" or (u.scheme == "http" and is_loopback(u.hostname))


def redirect_matches(registered: list[str], uri: str) -> bool:
    """Exact match, except loopback redirects (native apps such as Claude Code) match on any port (RFC 8252 7.3)."""
    if uri in registered:
        return True
    u = _parse(uri)
    if u is None or u.scheme != "http" or not is_loopback(u.hostname) or not valid_redirect(uri):
        return False
    for r in registered:
        ru = _parse(r)
        if (ru is not None and ru.scheme == "http" and ru.hostname == u.hostname
                and (ru.path or "/") == (u.path or "/") and ru.query == u.query):
            return True
    return False
