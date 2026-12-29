"""A stand-in for Google and a throwaway Keycloak that believes in it, for test_google_signin_live.py. Test-only.

Keycloak's own Google provider has Google's addresses built in, so the container is told that those names are this
machine and to trust a certificate made for the run. The stand-in checks what Google checks: client, redirect address,
PKCE, one use per code. It is NOT Google: its consent screen and account rules are not covered."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import re
import secrets
import socket
import ssl
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import httpx
import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from .signin_browser import App, Browser, Inbox

KEYCLOAK = Path(__file__).resolve().parents[3] / "infra" / "keycloak"
HOSTS = ("accounts.google.com", "oauth2.googleapis.com", "www.googleapis.com", "openidconnect.googleapis.com")
CLIENT, SECRET = "1234567890-standin.apps.googleusercontent.com", "standin-secret-not-real"
APP_URL, ADMIN_PASSWORD = "https://app.localhost/auth/callback", "admin-test-only"


@dataclass
class Person:
    """Someone with a Google account."""
    email: str
    given: str = "Grace"
    family: str = "Hopper"
    sub: str = field(default_factory=lambda: str(secrets.randbelow(10**20) + 10**20))


class Google(ThreadingHTTPServer):
    daemon_threads = allow_reuse_address = True

    def __init__(self, ip: str, folder: Path) -> None:
        self.person: Person | None = None  # who is signed in to Google; None = presses Cancel
        self.asked: list[dict[str, str]] = []  # what the consent screen was asked for
        self.traded: list[dict[str, str]] = []
        self.codes: dict[str, tuple[Person, dict[str, str]]] = {}
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        super().__init__((ip, 443), _Handler)
        self.ca = folder / "ca.pem"
        self._certificate(folder)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(self.ca, folder / "key.pem")
        self.socket = tls.wrap_socket(self.socket, server_side=True, do_handshake_on_connect=False)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def _certificate(self, folder: Path) -> None:
        key, now = rsa.generate_private_key(public_exponent=65537, key_size=2048), dt.datetime.now(dt.UTC)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "agora test stand-in")])
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
                .not_valid_after(now + dt.timedelta(days=1))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName(h) for h in HOSTS]), False)
                .add_extension(x509.BasicConstraints(ca=True, path_length=None), True).sign(key, hashes.SHA256()))
        self.ca.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        (folder / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                           serialization.NoEncryption()))
        self.ca.chmod(0o644)

    def claims(self, p: Person) -> dict:
        return {"sub": p.sub, "email": p.email, "email_verified": True, "name": f"{p.given} {p.family}",
                "given_name": p.given, "family_name": p.family, "picture": "https://example.org/face.png"}


class _Handler(BaseHTTPRequestHandler):
    server: Google

    def log_message(self, *_: object) -> None:
        pass

    def _say(self, status: int, body: dict | None = None, to: str = "") -> None:
        data = json.dumps(body or {}).encode()
        self.send_response(status)
        if to:
            self.send_header("Location", to)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        url, g = urlparse(self.path), self.server
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/o/oauth2/v2/auth":
            g.asked.append(q)
            if g.person is None:
                back = {"error": "access_denied"}
            else:
                back = {"code": secrets.token_urlsafe(16), "scope": q["scope"]}
                g.codes[back["code"]] = (g.person, q)
            self._say(302, to=f"{q['redirect_uri']}?{urlencode({**back, 'state': q['state']})}")
        elif url.path == "/oauth2/v3/certs":
            jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(g.key.public_key()))
            self._say(200, {"keys": [{**jwk, "kid": "standin", "alg": "RS256", "use": "sig"}]})
        elif url.path == "/v1/userinfo":
            person = next((p for t, (p, _) in g.codes.items() if self.headers["Authorization"] == f"Bearer at-{t}"), None)
            self._say(200, g.claims(person)) if person else self._say(401)
        else:
            self._say(404)

    def do_POST(self) -> None:
        g, raw = self.server, self.rfile.read(int(self.headers["Content-Length"])).decode()
        q = {k: v[0] for k, v in parse_qs(raw).items()}
        g.traded.append(q)
        person, asked = g.codes.get(q.get("code", ""), (None, {}))
        if (q.get("client_id"), q.get("client_secret")) != (CLIENT, SECRET):
            return self._say(401, {"error": "invalid_client"})
        proof = base64.urlsafe_b64encode(hashlib.sha256(q.get("code_verifier", "").encode()).digest()).rstrip(b"=").decode()
        if person is None or q["redirect_uri"] != asked["redirect_uri"] or proof != asked.get("code_challenge") or asked.get("used"):
            return self._say(400, {"error": "invalid_grant"})
        asked["used"] = "yes"
        now = int(time.time())
        token = jwt.encode({"iss": "https://accounts.google.com", "aud": CLIENT, "azp": CLIENT, "iat": now, "exp": now + 3600,
                            "nonce": asked.get("nonce"), **g.claims(person)}, g.key, "RS256", headers={"kid": "standin"})
        self._say(200, {"access_token": f"at-{q['code']}", "id_token": token, "expires_in": 3599, "token_type": "Bearer",
                        "scope": asked["scope"]})


class _ToStandin(httpx.HTTPTransport):
    """Google's names lead to the stand-in, everything else where it says."""

    def __init__(self, ip: str) -> None:
        super().__init__(verify=False)
        self.ip = ip

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host in HOSTS:
            request.headers["Host"] = request.url.host
            request.url = request.url.copy_with(host=self.ip)
        return super().handle_request(request)


class Stack:
    """Keycloak with this repository's realm file; `google_signin.py` is run against it like on a server."""

    def __init__(self, folder: Path) -> None:
        self.ip = self._docker("network", "inspect", "bridge", "-f", "{{(index .IPAM.Config 0).Gateway}}").strip()
        self.google, self.inbox = Google(self.ip, folder), Inbox()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.base, self.container = f"http://localhost:{self.port}", f"google-test-{self.port}"
        self.env_file = folder / ".env"
        image = os.environ.get("AGORA_KEYCLOAK_IMAGE") or re.search(
            r"image: (\S*keycloak/keycloak:\S+)", (KEYCLOAK.parent / "live-local" / "compose.yml").read_text())[1]
        hosts = [x for h in HOSTS for x in ("--add-host", f"{h}:{self.ip}")]
        self._docker("run", "-d", "--name", self.container, "-p", f"127.0.0.1:{self.port}:{self.port}", *hosts,
                     "--add-host", "host.docker.internal:host-gateway", "-e", "KC_BOOTSTRAP_ADMIN_USERNAME=admin",
                     "-e", f"KC_BOOTSTRAP_ADMIN_PASSWORD={ADMIN_PASSWORD}", "-e", f"KC_HOSTNAME={self.base}",
                     "-e", "KC_TRUSTSTORE_PATHS=/standin-ca.pem", "-v", f"{self.google.ca}:/standin-ca.pem:ro",
                     "-v", f"{KEYCLOAK}/themes/agora:/opt/keycloak/themes/agora:ro",
                     image, "start-dev", f"--http-port={self.port}")
        self.http, self._token, self._until = httpx.Client(timeout=120), "", 0.0

    def _docker(self, *args: str) -> str:
        return subprocess.run(["docker", *args], check=True, capture_output=True, text=True).stdout

    def wait(self, seconds: int = 300) -> None:
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            try:
                if self.http.get(f"{self.base}/realms/master").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(1)
        raise AssertionError(f"{self.container} did not start within {seconds} s")

    def close(self) -> None:
        self._docker("rm", "-f", "-v", self.container)
        self.google.shutdown()
        self.inbox.shutdown()

    def admin(self, method: str, path: str, body=None, realm: str = "agora"):
        if time.monotonic() > self._until:
            r = self.http.post(f"{self.base}/realms/master/protocol/openid-connect/token", data={
                "grant_type": "password", "client_id": "admin-cli", "username": "admin", "password": ADMIN_PASSWORD})
            self._token, self._until = r.raise_for_status().json()["access_token"], time.monotonic() + 30
        r = self.http.request(method, f"{self.base}/admin/realms{f'/{realm}' if realm else ''}{path}", json=body,
                              headers={"Authorization": f"Bearer {self._token}"})
        assert r.status_code < 400, (method, path, r.status_code, r.text)
        return r.json() if r.content else r.headers.get("location", "").rsplit("/", 1)[-1]

    def import_realm(self, realm: dict) -> None:
        env = {"AGORA_DOMAIN": "localhost", "SMTP_HOST": "host.docker.internal", "SMTP_PORT": str(self.inbox.port),
               "SMTP_AUTH": "false", "SMTP_STARTTLS": "false", "SMTP_FROM": "noreply@localhost.test",
               "AGORA_HOST_PREFIX": "", "SMTP_USER": "", "SMTP_PASSWORD": "", "GOOGLE_CLIENT_ID": "PLACEHOLDER"}
        text = re.sub(r"\$\{(\w+)(?::([^}]*))?\}", lambda m: env.get(m[1], m[2] or "test-only"), json.dumps(realm))
        for name in {r["realm"] for r in self.admin("GET", "", realm="")} - {"master"}:
            self.admin("DELETE", "", realm=name)
        self.admin("POST", "", json.loads(text), realm="")
        self.env_file.write_text(f"DOMAIN=example.org\nAGORA_HOST_PREFIX=agora-\nPUBLIC_SCHEME=https\nKC_ADMIN_USER=admin\n"
                                 f"KC_ADMIN_PASSWORD={ADMIN_PASSWORD}\nGOOGLE_CLIENT_ID=PLACEHOLDER\nOTHER=kept=as is\n")
        self.env_file.chmod(0o600)

    def script(self, what: str, typed: str = "", *more: str, google: bool = True) -> subprocess.CompletedProcess:
        """google_signin.py as the owner runs it; the stand-in also answers its question about the client."""
        env = {**os.environ, "AGORA_DOCKER": "docker", "SSL_CERT_FILE": str(self.google.ca), "no_proxy": "*",
               "AGORA_GOOGLE_TOKEN_URL": f"https://{HOSTS[1]}/token"}
        run = [sys.executable, "-c", _RESOLVE, self.ip] if google else [sys.executable]
        return subprocess.run([*run, str(KEYCLOAK / "google_signin.py"), what, "--env-file", str(self.env_file), "--container",
                               self.container, "--port", str(self.port), *more], input=typed, env=env, text=True,
                              capture_output=True, check=False)

    # ---- people and pages ------------------------------------------------------------------------------------------------
    def member(self, email: str = "", app: bool = False, role: str = "", password: bool = True, verified: bool = True) -> Member:
        name = "m" + secrets.token_hex(5)
        m = Member("", name, email or f"{name}@example.org", "Pw-" + secrets.token_urlsafe(16))
        creds = [{"type": "password", "value": m.password, "temporary": False}] if password else []
        if app:
            m.app = App(secrets.token_hex(10))
            creds.append({"type": "otp", "secretData": json.dumps({"value": m.app.secret}), "credentialData": json.dumps(
                {"subType": "totp", "digits": 6, "counter": 0, "period": 30, "algorithm": "HmacSHA1"})})
        m.id = self.admin("POST", "/users", {"username": name, "email": m.email, "emailVerified": verified, "enabled": True,
                                             "firstName": "Test", "lastName": "Person", "credentials": creds})
        self.admin("PUT", f"/users/{m.id}", {"requiredActions": []})
        if role:
            self.admin("POST", f"/users/{m.id}/role-mappings/realm", [self.admin("GET", f"/roles/{role}")])
        return m

    def found(self, email: str) -> dict | None:
        got = self.admin("GET", f"/users?email={email}&exact=true&briefRepresentation=false")
        return got[0] if got else None

    def linked(self, user_id: str) -> list[str]:
        return [f["identityProvider"] for f in self.admin("GET", f"/users/{user_id}/federated-identity")]

    def open(self, b: Browser | None = None, client: str = "agora-web", **extra: str) -> Browser:
        """The sign-in page as an app asks for it."""
        b = b or Browser(APP_URL)
        b.http = httpx.Client(transport=_ToStandin(self.ip), follow_redirects=False, timeout=60)
        b.verifier = secrets.token_urlsafe(48)  # type: ignore[attr-defined]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(b.verifier.encode()).digest()).rstrip(b"=")  # type: ignore[attr-defined]
        back = {"agora-web": APP_URL, "zulip": "https://chat.localhost/complete/oidc/"}[client]
        b.stop = back
        return b.go(f"{self.base}/realms/agora/protocol/openid-connect/auth?" + urlencode({
            "client_id": client, "redirect_uri": back, "response_type": "code", "scope": "openid",
            "code_challenge": challenge.decode(), "code_challenge_method": "S256", **extra}))

    def with_google(self, person: Person | None, client: str = "agora-web") -> Browser:
        """Press "Sign in with Google" on the sign-in page and come back."""
        self.google.person = person
        return self.open(client=client).link("broker/google/login")

    def token(self, b: Browser) -> dict:
        r = self.http.post(f"{self.base}/realms/agora/protocol/openid-connect/token", data={
            "grant_type": "authorization_code", "client_id": "agora-web", "code": b.code, "redirect_uri": APP_URL,
            "code_verifier": b.verifier})  # type: ignore[attr-defined]
        assert r.status_code == 200, r.text
        return r.json()


@dataclass
class Member:
    id: str
    name: str
    email: str
    password: str
    app: App | None = None


# Runs a script with Google's names leading to the stand-in, the way the container has it from --add-host.
_RESOLVE = """
import runpy, socket, sys
ip, script = sys.argv[1], sys.argv[2]
real = socket.getaddrinfo
socket.getaddrinfo = lambda host, *a, **k: real(ip if str(host).endswith('googleapis.com') else host, *a, **k)
sys.argv = sys.argv[2:]
runpy.run_path(script, run_name='__main__')
"""


def set_up_app(m: Member, b: Browser) -> Browser:
    assert b.where == "otp-setup", b.text
    secret = re.search(r'name="totpSecret" value="([^"]+)"', b.page)[1]
    m.app = App(secret, "sha256" if "SHA256" in b.link("mode=manual").page else "sha1")
    return b.send({"totp": m.app.code(), "userLabel": "phone"}, "kc-totp-settings-form")
