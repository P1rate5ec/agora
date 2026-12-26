"""Outgoing webhook client for third-party bots: address checks, signing, and a client with a fake for tests."""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import queue
import re
import socket
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlparse

from agora.core.config import get_settings
from agora.core.errors import BadRequest

MAX_REPLY_CHARS = 4000
log = logging.getLogger("agora.bots")


def sign(secret: str, timestamp: str, body: bytes) -> str:
    mac = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return "sha256=" + mac


def signature_header(secrets: Sequence[str], timestamp: str, body: bytes) -> str:
    """One signature, or two separated by a comma while an old secret is still valid after a rotation."""
    return ",".join(sign(s, timestamp, body) for s in secrets)


def verify(secret: str, timestamp: str, body: bytes, signature: str) -> bool:
    """What a bot does with `X-Agora-Signature`: any of the listed signatures may match (docs/bots.md)."""
    want = sign(secret, timestamp, body)
    return any(hmac.compare_digest(want, s.strip()) for s in signature.split(","))


_BLOCKED_NETS = tuple(ipaddress.ip_network(n) for n in (
    "100.64.0.0/10", "192.0.0.0/24", "198.18.0.0/15", "240.0.0.0/4", "64:ff9b::/96", "64:ff9b:1::/48",
    "0.0.0.0/8", "169.254.0.0/16", "2001:db8::/32", "fec0::/10",
    "2002::/16", "2001::/32"))
_HOST = re.compile(r"^(?=.{4,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]\.?$")


def _is_public_ip(ip: str) -> bool:
    a = ipaddress.ip_address(ip.split("%")[0])
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped is not None:
        a = a.ipv4_mapped
    if any(a in n for n in _BLOCKED_NETS if n.version == a.version):
        return False
    return a.is_global and not (a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a.is_multicast
                or a.is_unspecified)


def _own_hosts() -> set[str]:
    """Agora's own servers: a bot address never points back at them."""
    s = get_settings()
    urls = (s.public_base_url, s.zulip_url, s.mastodon_url, s.mastodon_public_url, s.jitsi_base_url, s.oidc_issuer)
    return {h.lower().rstrip(".") for u in urls if u and (h := urlparse(u).hostname)}


def validate_webhook_url(url: str) -> str:
    """Check at registration and on every edit: https on the standard port, a public host name, no credentials."""
    url = (url or "").strip()
    try:
        u = urlparse(url)
        port = u.port
    except ValueError as exc:
        raise BadRequest("that web address is not valid") from exc
    if u.scheme != "https":
        raise BadRequest("the web address must start with https://")
    host = (u.hostname or "").lower()
    if not host or u.username or u.password or re.search(r"[\s\\\x00-\x1f]", url):
        raise BadRequest("that web address is not valid")
    if port not in (None, 443):
        raise BadRequest("the web address must use the standard https port (443)")
    if host == "localhost" or host.rstrip(".").endswith((".local", ".internal", ".localhost")) or host.rstrip(".") in _own_hosts():
        raise BadRequest("the web address must be a public server of yours")
    try:
        public = _is_public_ip(host)
    except ValueError:  # a host name; resolved and checked again at every delivery
        public = _HOST.match(host.encode("idna").decode() if not host.isascii() else host) is not None
    if not public:
        raise BadRequest("the web address must be a public server of yours")
    return url.split("#", 1)[0]


DNS_TIMEOUT = 3.0


def _default_resolver(host: str) -> list[str]:
    """getaddrinfo has no timeout of its own: run it on a daemon thread and stop waiting after DNS_TIMEOUT."""
    out: queue.Queue[list[str] | OSError] = queue.Queue(1)

    def run() -> None:
        try:
            out.put([str(i[4][0]) for i in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)])
        except Exception as exc:  # noqa: BLE001 - always answer, or the caller waits for the whole timeout
            out.put(exc if isinstance(exc, OSError) else OSError("bad host name"))

    threading.Thread(target=run, name="agora-bot-dns", daemon=True).start()
    try:
        res = out.get(timeout=DNS_TIMEOUT)
    except queue.Empty as exc:
        raise OSError("name lookup timed out") from exc
    if isinstance(res, OSError):
        raise res
    return res


def resolve_public(host: str, resolver: Any = None) -> str | None:
    """Resolve once; return the first address only if EVERY resolved address is public, else None."""
    try:
        ips = (resolver or _default_resolver)(host)
    except OSError:
        return None
    if not ips or not all(_is_public_ip(i) for i in ips):
        return None
    return ips[0]


@dataclass(frozen=True)
class Result:
    """The outcome of one attempt. `problem` is a short code (deliveries.PROBLEMS has the words)."""

    ok: bool
    http_status: int | None = None
    reply: dict[str, Any] | None = None
    problem: str = ""
    retry: bool = False


class WebhookClient(Protocol):
    def send(self, url: str, body: bytes, headers: dict[str, str]) -> Result:
        """One attempt. Never raises."""
        ...


MAX_RESPONSE_BYTES = 64_000
TOTAL_TIMEOUT = 5.0
MAX_IN_FLIGHT = 32  # exchanges running at once in one process, abandoned slow ones included
RETRY_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})


class HttpWebhookClient:
    """Real client: https only (port 443 unless allow-listed), resolve once and validate every address, connect
    to the validated IP (Host header and SNI keep the hostname, certificate verification on), no redirects,
    streamed body (a compressed one is refused) with a hard byte cap and a total deadline."""

    def __init__(self, resolver: Any = None, transport: Any = None, allowed_ports: tuple[int, ...] = (443,)) -> None:
        self.resolver = resolver
        self.transport = transport
        self.allowed_ports = allowed_ports
        self._slots = threading.BoundedSemaphore(MAX_IN_FLIGHT)

    def post(self, url: str, body: bytes, headers: dict[str, str]) -> dict[str, Any] | None:
        return self.send(url, body, headers).reply

    def _target(self, url: str) -> tuple[str, str, int] | None:
        u = urlparse(url)
        host, port = u.hostname or "", u.port or 443
        if u.scheme != "https" or not host or u.username or u.password or port not in self.allowed_ports:
            return None
        if host.lower().rstrip(".") in _own_hosts():
            return None
        try:
            ip = host if _is_public_ip(host) else None
        except ValueError:
            ip = resolve_public(host, self.resolver)
        if ip is None:
            return None
        ip_host = f"[{ip}]" if ":" in ip else ip
        return f"https://{ip_host}:{port}{u.path or '/'}" + (f"?{u.query}" if u.query else ""), host, port

    def send(self, url: str, body: bytes, headers: dict[str, str]) -> Result:
        try:
            target = self._target(url)
        except Exception:  # noqa: BLE001 - an address that does not parse
            target = None
        if target is None:
            return Result(False, problem="address", retry=True)  # a name lookup may work again later
        address, host, port = target
        hdrs = {**headers, "Content-Type": "application/json", "Accept-Encoding": "identity",
                "Host": host if port == 443 else f"{host}:{port}"}
        return self._bounded(address, host, body, hdrs)

    def _bounded(self, address: str, host: str, body: bytes, hdrs: dict[str, str]) -> Result:
        """The exchange on its own thread with a wall-clock deadline: a server that sends its answer a byte at a time
        (headers included) can hold a slot for a while, never the caller."""
        import httpx

        if not self._slots.acquire(blocking=False):
            return Result(False, problem="timeout", retry=True)
        box: queue.Queue[Result] = queue.Queue(1)
        client = httpx.Client(transport=self.transport, timeout=TOTAL_TIMEOUT, follow_redirects=False, trust_env=False)

        def run() -> None:
            try:
                box.put(self._exchange(client, address, host, body, hdrs))
            finally:
                self._slots.release()

        threading.Thread(target=run, name="agora-bot-webhook", daemon=True).start()
        try:
            return box.get(timeout=TOTAL_TIMEOUT)
        except queue.Empty:
            try:
                client.close()  # ends the abandoned exchange at its next read
            except Exception:
                log.debug("closing a timed-out bot request failed", exc_info=True)
            return Result(False, problem="timeout", retry=True)

    @staticmethod
    def _exchange(client: Any, address: str, host: str, body: bytes, hdrs: dict[str, str]) -> Result:
        import httpx

        deadline = time.monotonic() + TOTAL_TIMEOUT
        try:
            with client as c, c.stream("POST", address, content=body, headers=hdrs, extensions={"sni_hostname": host}) as r:
                code = r.status_code
                if 300 <= code < 400:
                    return Result(False, code, problem="redirect")
                if code >= 400:
                    return Result(False, code, problem="http", retry=code in RETRY_STATUS)
                if r.headers.get("content-encoding", "identity").lower() not in ("", "identity"):
                    return Result(True, code, problem="bad_reply")  # not asked for; never decompress
                buf = bytearray()
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) > MAX_RESPONSE_BYTES:
                        return Result(True, code, problem="reply_too_large")
                    if time.monotonic() > deadline:
                        return Result(False, code, problem="timeout", retry=True)
        except httpx.TimeoutException:
            return Result(False, problem="timeout", retry=True)
        except Exception:  # noqa: BLE001 - refused, reset, bad certificate, protocol error
            return Result(False, problem="connect", retry=True)
        if not bytes(buf).strip():
            return Result(True, code)
        try:
            data = json.loads(bytes(buf))
        except ValueError:
            return Result(True, code, problem="bad_reply")
        return Result(True, code, data) if isinstance(data, dict) else Result(True, code, problem="bad_reply")


@dataclass
class FakeWebhookClient:
    """Tests: records every request; answers `results` in order (then `reply` with 200)."""

    reply: dict[str, Any] | None = None
    sent: list[tuple[str, bytes, dict[str, str]]] = field(default_factory=list)
    results: list[Result] = field(default_factory=list)

    def post(self, url: str, body: bytes, headers: dict[str, str]) -> dict[str, Any] | None:
        return self.send(url, body, headers).reply

    def send(self, url: str, body: bytes, headers: dict[str, str]) -> Result:
        self.sent.append((url, body, headers))
        return self.results.pop(0) if self.results else Result(True, 200, self.reply)


_client: WebhookClient | None = None


def get_webhook_client() -> WebhookClient:
    global _client
    if _client is None:
        _client = HttpWebhookClient()
    return _client


def set_webhook_client(c: WebhookClient | None) -> None:
    global _client
    _client = c


def headers_for(secrets: Sequence[str], delivery_id: str, attempt: int, body: bytes,
                now: float | None = None) -> dict[str, str]:
    ts = str(int(time.time() if now is None else now))
    return {"X-Agora-Timestamp": ts, "X-Agora-Signature": signature_header(secrets, ts, body),
            "X-Agora-Delivery": delivery_id, "X-Agora-Attempt": str(attempt), "User-Agent": "Agora-Bot-Gateway/1"}
