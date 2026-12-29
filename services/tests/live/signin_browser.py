"""What a member holds and does at the sign-in pages, scripted over plain HTTP: a browser with path-aware cookies, an
authenticator app, a software passkey / security key, and a mail inbox. Test-only (test_signin_live.py)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import socketserver
import struct
import threading
import time
from email import message_from_bytes
from urllib.parse import parse_qs, urljoin, urlparse

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from .sso_browser import form


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# ---- mail ----------------------------------------------------------------------------------------------------------
class _Smtp(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        say = lambda line: self.wfile.write(line + b"\r\n")
        say(b"220 inbox")
        while raw := self.rfile.readline():
            verb = raw[:4].upper()
            if verb == b"DATA":
                say(b"354 go on")
                lines = []
                while (line := self.rfile.readline()) not in (b".\r\n", b""):
                    lines.append(line[1:] if line.startswith(b"..") else line)
                self.server.inbox.append(message_from_bytes(b"".join(lines)))  # type: ignore[attr-defined]
            if verb == b"QUIT":
                say(b"221 bye")
                return
            say(b"250 ok")


class Inbox(socketserver.ThreadingTCPServer):
    """A mail server that keeps what it gets."""
    allow_reuse_address = daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("0.0.0.0", 0), _Smtp)  # the container reaches it through host.docker.internal
        self.inbox: list = []
        self.port: int = self.server_address[1]
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def count(self, to: str) -> int:
        return sum(1 for m in list(self.inbox) if to in (m["To"] or ""))

    def link(self, to: str, after: int = 0, wait: float = 30) -> str:
        """The first link in the newest mail to `to`, waiting until more than `after` of them have come."""
        until = time.monotonic() + wait
        while self.count(to) <= after:
            assert time.monotonic() < until, f"no mail for {to}"
            time.sleep(0.2)
        mail = [m for m in self.inbox if to in (m["To"] or "")][-1]
        text = next(p for p in mail.walk() if p.get_content_type() == "text/plain").get_payload(decode=True).decode()
        return re.search(r"https?://\S+", text)[0]


# ---- browser -------------------------------------------------------------------------------------------------------
class Browser:
    """Follows redirects and keeps cookies by path. Stops before leaving for `stop` (the app's own address)."""

    def __init__(self, stop: str) -> None:
        self.stop, self.url, self.page, self.status = stop, "", "", 0
        self.jar: dict[tuple[str, str], str] = {}
        self.http = httpx.Client(follow_redirects=False, timeout=60)

    def go(self, url: str, data: dict | None = None) -> Browser:
        method = "GET" if data is None else "POST"
        for _ in range(20):
            path = urlparse(url).path
            cookies = "; ".join(f"{n}={v}" for (p, n), v in self.jar.items() if path.startswith(p))
            r = self.http.request(method, url, data=data, headers={"Cookie": cookies} if cookies else {})
            for raw in r.headers.get_list("set-cookie"):
                name, _, rest = raw.partition("=")
                where = re.search(r"path=([^;]+)", raw, re.IGNORECASE)
                key = (where[1] if where else "/", name.strip())
                if re.search(r"max-age=0|expires=thu, 01[ -]jan[ -]1970", raw, re.IGNORECASE):
                    self.jar.pop(key, None)
                else:
                    self.jar[key] = rest.split(";", 1)[0]
            self.url, self.page, self.status = url, r.text, r.status_code
            if not r.is_redirect:
                return self
            url, method, data = urljoin(url, r.headers["location"]), "GET", None
            if url.startswith(self.stop):
                self.url, self.page = url, ""
                return self
        raise AssertionError(f"too many redirects at {url}")

    @property
    def code(self) -> str | None:
        """The authorization code, once the sign-in has gone back to the app."""
        return parse_qs(urlparse(self.url).query).get("code", [None])[0] if self.url.startswith(self.stop) else None

    @property
    def where(self) -> str:
        """Which page this is: `app`, `error`, or the name of the form on it."""
        if self.url.startswith(self.stop):
            return "app" if self.code else "error"
        for name, mark in (("otp-setup", 'id="kc-totp-settings-form"'), ("otp", 'id="kc-otp-login-form"'),
                           ("recovery-setup", 'id="kc-recovery-codes-settings-form"'),
                           ("recovery", 'name="recoveryCodeInput"'), ("new-password", 'id="kc-passwd-update-form"'),
                           ("key-setup", 'name="attestationObject"'), ("sign-in", 'id="kc-form-login"'),
                           ("key", 'id="webauth"'), ("reset", 'id="kc-reset-password-form"'),
                           ("choose", 'name="authenticationExecution"'), ("profile", 'id="kc-idp-review-profile-form"'),
                           ("error", 'id="kc-error-message"')):
            if mark in self.page:
                return name
        return "other"

    def send(self, fields: dict[str, str], form_id: str | None = None) -> Browser:
        action, hidden = form(self.page, form_id)
        return self.go(urljoin(self.url, action), {**hidden, **fields})

    def link(self, pattern: str) -> Browser:
        m = re.search(rf"""href=["']+([^"']*{pattern}[^"']*)["']""", self.page)
        assert m, f"no link like {pattern} on {self.where}: {self.text}"
        return self.go(urljoin(self.url, html.unescape(m[1])))

    def choose(self, wanted: str) -> Browser:
        """"Try another way", then the method with the title `wanted`."""
        choices = self.another_way()
        return self.go(urljoin(self.url, form(self.page, "kc-select-credential-form")[0]),
                       {"authenticationExecution": choices[wanted]})

    def another_way(self) -> dict[str, str]:
        """The other methods the page offers, by title; empty when it offers none."""
        if self.where != "choose":
            if "kc-select-try-another-way-form" not in self.page:
                return {}
            action, hidden = form(self.page, "kc-select-try-another-way-form")
            self.go(urljoin(self.url, action), {**hidden, "tryAnotherWay": "on"})
        return self.choices()

    def choices(self) -> dict[str, str]:
        pairs = re.findall(r'name="authenticationExecution" value="([^"]+)".*?select-auth-box-headline[^>]*>\s*([^<]+?)\s*<',
                           self.page, re.DOTALL)
        return {title: value for value, title in pairs}

    @property
    def text(self) -> str:
        body = re.sub(r"(?s)<(script|style|head).*?</\1>", " ", self.page)
        return f"[{self.status} {self.url[:160]}] " + " ".join(html.unescape(re.sub(r"<[^>]+>", " ", body)).split())[:600]


# ---- authenticator app ---------------------------------------------------------------------------------------------
class App:
    """An authenticator app. Codes are single use at the server, so each call gives one from a new 30-second step."""

    def __init__(self, secret: str, algorithm: str = "sha1") -> None:
        self.secret, self.algorithm, self.last = secret, algorithm, 0

    def code(self) -> str:
        step = max(int(time.time()) // 30, self.last + 1)
        # The server also takes the next step's code (clock drift); wait only when even that one is in the future.
        time.sleep(max(0.0, (step - 1) * 30 - time.time() + 0.5))
        self.last = step
        digest = hmac.new(self.secret.encode(), struct.pack(">Q", step), self.algorithm).digest()
        at = digest[-1] & 15
        return f"{(struct.unpack('>I', digest[at:at + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


# ---- passkey / security key ----------------------------------------------------------------------------------------
def _cbor(x) -> bytes:  # just what an attestation needs
    def head(major: int, n: int) -> bytes:
        return bytes([major << 5 | n]) if n < 24 else bytes([major << 5 | 24, n]) if n < 256 else \
            bytes([major << 5 | 25]) + struct.pack(">H", n)
    if isinstance(x, int):
        return head(0, x) if x >= 0 else head(1, -1 - x)
    if isinstance(x, bytes):
        return head(2, len(x)) + x
    if isinstance(x, str):
        return head(3, len(x)) + x.encode()
    return head(5, len(x)) + b"".join(_cbor(k) + _cbor(v) for k, v in x.items())


class Key:
    """One WebAuthn credential (ES256, user verified, no attestation)."""

    def __init__(self, origin: str) -> None:
        self.origin, self.id, self.count = origin, os.urandom(32), 0
        self.private = ec.generate_private_key(ec.SECP256R1())
        self.rp = hashlib.sha256((urlparse(origin).hostname or "").encode()).digest()

    def _client(self, kind: str, page: str) -> bytes:
        challenge = re.search(r"challenge\s*[:=]\s*['\"]([\w\-]+)", page)
        assert challenge, "no WebAuthn challenge on the page"
        return json.dumps({"type": kind, "challenge": challenge[1], "origin": self.origin, "crossOrigin": False}).encode()

    def register(self, b: Browser) -> Browser:
        point = self.private.public_key().public_bytes(serialization.Encoding.X962,
                                                       serialization.PublicFormat.UncompressedPoint)
        cose = _cbor({1: 2, 3: -7, -1: 1, -2: point[1:33], -3: point[33:]})
        data = self.rp + b"\x45" + struct.pack(">I", 0) + bytes(16) + struct.pack(">H", 32) + self.id + cose
        client = self._client("webauthn.create", b.page)
        return b.send({"clientDataJSON": b64u(client), "publicKeyCredentialId": b64u(self.id), "transports": "internal",
                       "attestationObject": b64u(_cbor({"fmt": "none", "attStmt": {}, "authData": data})),
                       "authenticatorLabel": "test key " + secrets.token_hex(2), "error": ""}, "register")

    def answer(self, b: Browser, user_id: str) -> Browser:
        self.count += 1
        data = self.rp + b"\x05" + struct.pack(">I", self.count)
        client = self._client("webauthn.get", b.page)
        sig = self.private.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return b.send({"clientDataJSON": b64u(client), "authenticatorData": b64u(data), "signature": b64u(sig),
                       "credentialId": b64u(self.id), "userHandle": b64u(user_id.encode()), "error": ""}, "webauth")
