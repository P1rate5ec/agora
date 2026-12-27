"""Calls to a model endpoint a member typed in: a guarded HTTPS POST that cannot be turned against Agora's own network.

https only (ports 443 and 8443), no user info, query or fragment. The host is resolved ONCE and every address must be
a public one (private, loopback, link-local, cloud metadata, shared, reserved and embedded-IPv4 forms are refused);
the connection then goes to that checked address while TLS still verifies the host name, so a second DNS answer cannot
redirect it. Redirects are never followed, nothing is decompressed, the answer is capped at MAX_BYTES and the whole
exchange at DEADLINE_S. With AGORA_EGRESS_PROXY set the call goes through that proxy. Errors carry a plain sentence:
never the address, the key or what the server said. Tests use `set_transport` / `set_resolver`; nothing here touches
the network in tests.
"""
from __future__ import annotations

import ipaddress
import json
import os
import socket
import threading
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import httpx

from agora.core.errors import BadRequest

MAX_BYTES = 1_048_576
IO_TIMEOUT_S = 60.0
DEADLINE_S = 90.0
PORTS = (443, 8443)
Resolver = Callable[[str, int], list[str]]
_EXTRA_BLOCKED = tuple(ipaddress.ip_network(n) for n in ("100.64.0.0/10", "192.0.0.0/24", "198.18.0.0/15"))
_NAT64 = (ipaddress.ip_network("64:ff9b::/96"),)  # the IPv4 address is in the last 32 bits
# Never public: old "::1.2.3.4" addresses, and local-use NAT64 (it keeps the IPv4 address elsewhere).
_NEVER = (ipaddress.ip_network("::/96"), ipaddress.ip_network("64:ff9b:1::/48"))


class EndpointError(Exception):
    """A call that did not give an answer. `str(exc)` is safe to show to the group."""


def _system_resolve(host: str, port: int) -> list[str]:
    return [str(i[4][0]) for i in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


_resolver: Resolver = _system_resolve
_transport: httpx.BaseTransport | None = None


def set_resolver(r: Resolver | None) -> None:
    global _resolver
    _resolver = r or _system_resolve


def set_transport(t: httpx.BaseTransport | None) -> None:
    """Tests: replace the network. The address checks still run."""
    global _transport
    _transport = t


def ip_allowed(addr: str) -> bool:
    """True only for a public unicast address (IPv4 hidden inside IPv6 is checked as IPv4)."""
    try:
        ip = ipaddress.ip_address(addr.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return ip_allowed(str(ip.ipv4_mapped))
        if ip.sixtofour is not None:
            return ip_allowed(str(ip.sixtofour))
        if any(ip in n for n in _NEVER):
            return False
        if any(ip in n for n in _NAT64):
            return ip_allowed(str(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)))
        if ip.teredo is not None or ip.is_site_local:
            return False
    elif any(ip in n for n in _EXTRA_BLOCKED):
        return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified or ip.is_loopback
                                 or ip.is_link_local or ip.is_private)


def clean_base_url(url: str) -> str:
    """The address as stored: https://host[:port][/path], without a trailing /v1. Raises BadRequest in plain words."""
    try:
        u = urlsplit(url.strip())
        port = u.port
    except ValueError:
        raise BadRequest("this is not a valid web address") from None
    host = (u.hostname or "").lower().rstrip(".")
    if u.scheme != "https" or not host:
        raise BadRequest("the address must start with https://")
    if u.username or u.password or u.query or u.fragment:
        raise BadRequest("use the plain address, without a name, password, ? or #")
    if port not in (None, *PORTS):
        raise BadRequest("the address must use port 443 or 8443")
    try:
        literal: str | None = str(ipaddress.ip_address(host))
    except ValueError:
        literal = None
    internal = "." not in host or host.endswith((".local", ".internal", ".localhost", ".lan", ".home.arpa"))
    if (literal is not None and not ip_allowed(literal)) or (literal is None and internal):
        raise BadRequest("Agora can only reach public addresses. For a model inside your own network, run the exam "
                         "on your own server instead")
    path = u.path.rstrip("/").removesuffix("/v1").rstrip("/")
    netloc = f"[{host}]" if ":" in host else host
    return f"https://{netloc}{f':{port}' if port not in (None, 443) else ''}{path}"


def _pinned(host: str, port: int) -> str:
    try:
        return host if ip_allowed(str(ipaddress.ip_address(host))) else _refuse()
    except ValueError:
        pass
    try:
        addrs = _resolver(host, port)
    except OSError:
        raise EndpointError("the model's address could not be found") from None
    if not addrs or not all(ip_allowed(a) for a in addrs):
        _refuse()
    return addrs[0]


def _refuse() -> str:
    raise EndpointError("the model's address does not lead to a public server")


def _exchange(client: httpx.Client, url: str, headers: dict[str, str], body: bytes) -> dict[str, Any]:
    u = urlsplit(url)
    host, port = u.hostname or "", u.port or 443
    extensions: dict[str, Any] = {}
    target = url
    if os.environ.get("AGORA_EGRESS_PROXY", "").strip():
        clean_base_url(f"https://{u.netloc}")  # the proxy resolves names; literal private addresses stop here
    else:
        ip = _pinned(host, port)
        target = f"https://{f'[{ip}]' if ':' in ip else ip}:{port}{u.path}"
        extensions["sni_hostname"] = host
    sent = {**headers, "Host": u.netloc, "Content-Type": "application/json", "Accept": "application/json",
            "Accept-Encoding": "identity", "User-Agent": "Agora-HouseExam/1"}
    with client.stream("POST", target, content=body, headers=sent, extensions=extensions) as r:
        if r.status_code in (401, 403):
            raise EndpointError("the model's server refused the access key")
        if r.status_code == 429:
            raise EndpointError("the model's server is busy or over its limit")
        if r.status_code != 200:  # includes every redirect: they are never followed
            raise EndpointError(f"the model's server answered with an error ({r.status_code})")
        if r.headers.get("content-encoding", "identity").lower() != "identity":
            raise EndpointError("the model's server sent an answer in a form Agora does not read")
        buf = bytearray()
        for chunk in r.iter_bytes():
            buf += chunk
            if len(buf) > MAX_BYTES:
                raise EndpointError("the model's answer was too large")
    try:
        doc = json.loads(bytes(buf))
    except (ValueError, RecursionError):
        doc = None
    if not isinstance(doc, dict):
        raise EndpointError("the model's server sent an answer Agora could not read")
    return doc


def post_json(url: str, headers: dict[str, str], payload: dict[str, Any]) -> dict[str, Any]:
    """POST and return the JSON object, or raise EndpointError. Runs in a worker thread with a hard deadline."""
    proxy = os.environ.get("AGORA_EGRESS_PROXY", "").strip() or None
    client = httpx.Client(transport=_transport, proxy=None if _transport else proxy, timeout=IO_TIMEOUT_S,
                          follow_redirects=False, trust_env=False)
    box: dict[str, Any] = {}

    def run() -> None:
        try:
            box["doc"] = _exchange(client, url, headers, json.dumps(payload).encode())
        except EndpointError as exc:
            box["error"] = str(exc)
        except Exception:  # noqa: BLE001 - reported as a plain sentence below; the exception may quote the address
            box["error"] = "the model's server could not be reached"

    t = threading.Thread(target=run, name="houseexam-endpoint", daemon=True)
    t.start()
    t.join(DEADLINE_S)
    client.close()
    if "doc" not in box:
        raise EndpointError(box.get("error") or "the model's server took too long to answer")
    return box["doc"]
