"""What each supported MCP revision requires around a message: versions, headers, HTTP status codes, error shapes.

- 2026-07-28 ("modern"): no handshake; every request names its version in the header and in `_meta`, and repeats the
  method (and tool name) in headers. A mismatch, a missing header or an unknown version is refused before anything runs.
- 2025-11-25 and 2025-06-18 ("legacy"): `initialize` first; a request without a version header counts as legacy."""
from __future__ import annotations

import base64
import binascii
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from urllib.parse import urlparse

from . import oauth_urls

MODERN, LEGACY = ("2026-07-28",), ("2025-11-25", "2025-06-18")
SUPPORTED = (*MODERN, *LEGACY)
PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL = -32700, -32600, -32601, -32602, -32603
HEADER_MISMATCH, UNSUPPORTED_VERSION = -32020, -32022
META = "io.modelcontextprotocol/"


@dataclass
class Reply:
    """One HTTP answer. `body` None means no content (202)."""

    body: dict[str, Any] | None
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)


class ProtocolError(Exception):
    def __init__(self, code: int, message: str, status: int = 400, data: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.status, self.data = code, message, status, data


def error(rid: Any, code: int, message: str, status: int = 200, data: dict[str, Any] | None = None) -> Reply:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return Reply({"jsonrpc": "2.0", "id": rid, "error": err}, status)


def dumps(value: Any) -> str:
    """JSON with dates as ISO 8601."""
    def other(v: Any) -> Any:
        return v.isoformat() if isinstance(v, datetime | date) else sorted(v) if isinstance(v, set | frozenset) else str(v)

    return json.dumps(value, default=other, ensure_ascii=False)


def _unsupported(version: Any) -> ProtocolError:
    return ProtocolError(UNSUPPORTED_VERSION, "Unsupported protocol version", 400,
                         {"supported": list(SUPPORTED), "requested": str(version)[:40]})


def _decoded(value: str) -> str:
    """`Mcp-Name` may be `=?base64?...?=` when the name holds characters a header cannot."""
    if not (value.startswith("=?base64?") and value.endswith("?=")):
        return value
    try:
        return base64.b64decode(value[9:-2], validate=True).decode()
    except (binascii.Error, ValueError) as exc:
        raise ProtocolError(HEADER_MISMATCH, "Header mismatch: Mcp-Name is not valid Base64") from exc


def check(method: str, params: dict[str, Any], headers: Mapping[str, str]) -> str:
    """The revision this request speaks, or ProtocolError. `headers` must be case-insensitive (Starlette's are)."""
    raw = params.get("_meta")
    meta: dict[str, Any] = raw if isinstance(raw, dict) else {}
    sent, inside = headers.get("mcp-protocol-version"), meta.get(META + "protocolVersion")
    if inside is None and (sent is None or method == "initialize"):
        return LEGACY[0]
    version = sent if inside is None else inside
    if version not in SUPPORTED:
        raise _unsupported(version)
    if inside is not None and sent != inside:
        raise ProtocolError(HEADER_MISMATCH, "Header mismatch: MCP-Protocol-Version must match the version in _meta")
    if version in LEGACY:
        return str(version)
    if method == "initialize":  # this revision has no handshake: name the ones that do
        raise _unsupported(version)
    if headers.get("mcp-method") != method:
        raise ProtocolError(HEADER_MISMATCH, "Header mismatch: Mcp-Method must match the method in the body")
    if method == "tools/call" and _decoded(headers.get("mcp-name") or "") != params.get("name"):
        raise ProtocolError(HEADER_MISMATCH, "Header mismatch: Mcp-Name must match the tool name in the body")
    if inside is None or not isinstance(meta.get(META + "clientCapabilities"), dict):
        raise ProtocolError(INVALID_PARAMS, f"_meta must carry {META}protocolVersion and {META}clientCapabilities")
    return str(version)


def origin_allowed(origin: str | None) -> bool:
    """Browsers send Origin; AI apps and servers mostly do not. A web page may call only when it is Agora's own or is
    listed in AGORA_MCP_ALLOWED_ORIGINS. A desktop app's own scheme (vscode-file://...) is not a web page."""
    if not origin:
        return True
    allowed = {o.strip().rstrip("/") for o in os.environ.get("AGORA_MCP_ALLOWED_ORIGINS", "").split(",") if o.strip()}
    if origin in allowed:
        return True
    u = urlparse(origin)
    if u.scheme in ("http", "https"):
        own = {f"{b.scheme}://{b.netloc}" for b in map(urlparse, (oauth_urls.web_url(), oauth_urls.base_url(), oauth_urls.mcp_url()))}
        return origin in own
    return bool(u.scheme and u.netloc) and not u.scheme.endswith("-extension")
