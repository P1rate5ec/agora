"""A throwaway Keycloak with this repository's realm for test_signin_live.py: import (also as an earlier version of the
file left it), members with the factors a test needs, a second realm standing in for an outside provider."""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlencode

import httpx
import pytest

from .signin_browser import App, Browser, Inbox, Key

INFRA = Path(__file__).resolve().parents[3] / "infra"
REALM_FILE = INFRA / "keycloak" / "agora-realm.json"
APPLY = INFRA / "keycloak" / "apply_signin.py"
APP_URL = "https://app.localhost/auth/callback"
ADMIN_PASSWORD = "admin-test-only"
OLD_SUBFLOW = "agora-reset-credentials conditional otp"
PASSKEY, SECURITY_KEY = "webauthn-register-passwordless", "webauthn-register"
OLD_APP: dict[str, Member] = {}  # set up an app on the older realm, through the page, before it was brought up to date
signin_live = pytest.mark.skipif(not os.environ.get("AGORA_LIVE_SIGNIN") or not shutil.which("docker"),
                                 reason="needs AGORA_LIVE_SIGNIN=1 and Docker")


def earlier(realm: dict) -> dict:
    """The realm as the file described it before the second step also covered resets and outside providers."""
    r = copy.deepcopy(realm)
    flows = {f["alias"]: f for f in r["authenticationFlows"]}
    r["otpPolicyAlgorithm"] = "HmacSHA256"
    for k in ("ssoSessionIdleTimeoutRememberMe", "ssoSessionMaxLifespanRememberMe", "otpPolicyInitialCounter",
              "otpPolicyLookAheadWindow", "otpPolicyCodeReusable"):
        r.pop(k)
    r["requiredActions"] = [a for a in r["requiredActions"] if a["alias"] != "VERIFY_EMAIL"]
    new = {"agora-reset-member-step", "agora-post-broker-member-step", "agora-reset-mfa-admin", "agora-reset-mfa-moderator",
           "agora-reset-factor-admin", "agora-reset-factor-moderator"}
    r["authenticationFlows"] = [f for f in r["authenticationFlows"] if f["alias"] not in new]
    for alias in ("agora-reset-credentials", "agora-post-broker"):
        flows[alias]["authenticationExecutions"] = [e for e in flows[alias]["authenticationExecutions"]
                                                    if e.get("flowAlias") not in new]
    flows["agora-post-broker"]["authenticationExecutions"].pop(0)
    member = flows["agora-member-otp"]
    member["authenticationExecutions"] = [e for e in member["authenticationExecutions"] if e["authenticator"] not in
                                          ("conditional-credential", "webauthn-authenticator-passwordless")]
    member["authenticationExecutions"][-1]["priority"] = 60

    def step(req: str, place: int, **what: str) -> dict:
        return {**what, "requirement": req, "userSetupAllowed": False, "autheticatorFlow": "flowAlias" in what,
                "priority": place}
    flows["agora-reset-credentials"]["authenticationExecutions"].append(step("CONDITIONAL", 40, flowAlias=OLD_SUBFLOW))
    r["authenticationFlows"].append({
        "alias": OLD_SUBFLOW, "providerId": "basic-flow", "topLevel": False, "builtIn": False, "authenticationExecutions": [
            step("REQUIRED", 10, authenticator="conditional-user-configured"),
            step("REQUIRED", 20, authenticator="reset-otp")]})
    used = {e.get("authenticatorConfig") for f in r["authenticationFlows"] for e in f["authenticationExecutions"]}
    r["authenticatorConfig"] = [c for c in r["authenticatorConfig"] if c["alias"] in used]
    return r


@dataclass
class Member:
    id: str
    name: str
    email: str
    password: str
    app: App | None = None
    keys: dict[str, Key] = field(default_factory=dict)


class Stack:
    def __init__(self) -> None:
        self.inbox = Inbox()
        reuse = os.environ.get("AGORA_LIVE_SIGNIN_REUSE", "")  # "<container>:<port>" of one that already runs
        self.own = not reuse
        if reuse:
            self.container, port = reuse.split(":")
        else:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = str(s.getsockname()[1])
            self.container = f"signin-test-{port}"
            image = os.environ.get("AGORA_KEYCLOAK_IMAGE") or re.search(
                r"image: (\S*keycloak/keycloak:\S+)", (INFRA / "live-local" / "compose.yml").read_text())[1]
            # The same port inside and outside: the stand-in provider is called by the browser and by Keycloak itself.
            self._docker("run", "-d", "--name", self.container, "-p", f"127.0.0.1:{port}:{port}",
                         "--add-host", "host.docker.internal:host-gateway", "-e", "KC_BOOTSTRAP_ADMIN_USERNAME=admin",
                         "-e", f"KC_BOOTSTRAP_ADMIN_PASSWORD={ADMIN_PASSWORD}", "-e", f"KC_HOSTNAME=http://localhost:{port}",
                         "-e", "AGORA_DOMAIN=example.org", "-e", "AGORA_HOST_PREFIX=",
                         "-v", f"{INFRA}/keycloak/themes/agora:/opt/keycloak/themes/agora:ro",
                         image, "start-dev", f"--http-port={port}")
        self.base = f"http://localhost:{port}"
        self.http, self._token, self._until = httpx.Client(timeout=120), "", 0.0

    def _docker(self, *args: str, **kw) -> subprocess.CompletedProcess:
        return subprocess.run(["docker", *args], check=True, capture_output=True, text=True, **kw)

    def wait(self, seconds: int = 900) -> None:
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            try:
                if self.http.get(f"{self.base}/realms/master").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(2)
        raise AssertionError(f"{self.container} did not start within {seconds} s")

    def close(self) -> None:
        if self.own:
            self._docker("rm", "-f", "-v", self.container)
        self.inbox.shutdown()

    # ---- admin ---------------------------------------------------------------------------------------------------
    def admin(self, method: str, path: str, body=None, realm: str = "agora"):
        if time.monotonic() > self._until:
            r = self.http.post(f"{self.base}/realms/master/protocol/openid-connect/token", data={
                "grant_type": "password", "client_id": "admin-cli", "username": "admin", "password": ADMIN_PASSWORD})
            r.raise_for_status()
            self._token, self._until = r.json()["access_token"], time.monotonic() + 30
        r = self.http.request(method, f"{self.base}/admin/realms{f'/{realm}' if realm else ''}{path}", json=body,
                              headers={"Authorization": f"Bearer {self._token}"})
        assert r.status_code < 400, (method, path, r.status_code, r.text)
        return r.json() if r.content else r.headers.get("location", "").rsplit("/", 1)[-1]

    def import_realm(self, realm: dict) -> None:
        """What the start-up import does with the file: fill in ${VAR:default}, then create the realm."""
        env = {"AGORA_DOMAIN": "localhost", "SMTP_HOST": "host.docker.internal", "SMTP_PORT": str(self.inbox.port),
               "SMTP_AUTH": "false", "SMTP_STARTTLS": "false", "SMTP_FROM": "noreply@localhost.test"}
        text = re.sub(r"\$\{(\w+)(?::([^}]*))?\}", lambda m: env.get(m[1], m[2] or ("" if m[1] in (
            "AGORA_HOST_PREFIX", "SMTP_USER", "SMTP_PASSWORD") else "test-only")), json.dumps(realm))
        for name in {r["realm"] for r in self.admin("GET", "", realm="")} - {"master"}:
            self.admin("DELETE", "", realm=name)
        self.admin("POST", "", json.loads(text), realm="")
        self._outside_provider()

    def _outside_provider(self) -> None:
        self.admin("POST", "", {"realm": "outside", "enabled": True, "clients": [{
            "clientId": "agora", "secret": "outside-test-only", "publicClient": False, "standardFlowEnabled": True,
            "redirectUris": [f"{self.base}/realms/agora/broker/*"]}]}, realm="")
        idp = self.admin("GET", "/identity-provider/instances/orcid")
        oidc = f"{self.base}/realms/outside/protocol/openid-connect"
        idp["config"] |= {"authorizationUrl": f"{oidc}/auth", "tokenUrl": f"{oidc}/token", "jwksUrl": f"{oidc}/certs",
                          "userInfoUrl": f"{oidc}/userinfo", "issuer": f"{self.base}/realms/outside",
                          "clientId": "agora", "clientSecret": "outside-test-only"}
        self.admin("PUT", "/identity-provider/instances/orcid", idp)

    def apply(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(APPLY), "--container", self.container, "--port",
                               self.base.rsplit(":", 1)[1], *args], text=True,
                              check=False, capture_output=True, env={**os.environ, "AGORA_DOCKER": "docker", "KC_ADMIN_USER": "admin",
                                                                      "KC_ADMIN_PASSWORD": ADMIN_PASSWORD})

    # ---- people --------------------------------------------------------------------------------------------------
    def member(self, app: str | None = None, role: str = "", setup: bool = False, realm: str = "agora",
               email: str = "") -> Member:
        """A member; `app` is the algorithm of an authenticator already set up, `setup` asks for one at sign-in."""
        name = "m" + secrets.token_hex(5)
        m = Member("", name, email or f"{name}@example.org", "Pw-" + secrets.token_urlsafe(16))
        creds = [{"type": "password", "value": m.password, "temporary": False}]
        if app:
            m.app = App(secrets.token_hex(10), app)
            creds.append({"type": "otp", "secretData": json.dumps({"value": m.app.secret}), "credentialData": json.dumps(
                {"subType": "totp", "digits": 6, "counter": 0, "period": 30, "algorithm": f"Hmac{app.upper()}"})})
        m.id = self.admin("POST", "/users", {"username": name, "email": m.email, "emailVerified": True, "enabled": True,
                                             "firstName": "Test", "lastName": "Person", "credentials": creds}, realm)
        # A new account gets the realm's default action whatever the request says, so set the wanted state after it.
        self.admin("PUT", f"/users/{m.id}", {"requiredActions": ["CONFIGURE_TOTP"] if setup else []}, realm)
        if role:
            self.admin("POST", f"/users/{m.id}/role-mappings/realm", [self.admin("GET", f"/roles/{role}")])
        return m

    def outside(self, m: Member | None = None, email: str = "") -> Member:
        """Someone at the outside provider, linked to member `m` when given."""
        o = self.member(realm="outside", email=email)
        if m:
            self.admin("POST", f"/users/{m.id}/federated-identity/orcid", {"userId": o.id, "userName": o.name})
        return o

    def credentials(self, m: Member) -> dict[str, dict]:
        return {c["type"]: c for c in self.admin("GET", f"/users/{m.id}/credentials")}

    # ---- pages ---------------------------------------------------------------------------------------------------
    def open(self, b: Browser | None = None, **extra: str) -> Browser:
        b = b or Browser(APP_URL)
        b.verifier = secrets.token_urlsafe(48)  # type: ignore[attr-defined]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(b.verifier.encode()).digest()).rstrip(b"=")  # type: ignore[attr-defined]
        q = {"client_id": "agora-web", "redirect_uri": APP_URL, "response_type": "code", "scope": "openid",
             "code_challenge": challenge.decode(), "code_challenge_method": "S256", **extra}
        return b.go(f"{self.base}/realms/agora/protocol/openid-connect/auth?{urlencode(q)}")

    def sign_in(self, m: Member, **fields: str) -> Browser:
        return self.open().send({"username": m.name, "password": m.password, **fields}, "kc-form-login")

    def via_provider(self, o: Member) -> Browser:
        return self.open(kc_idp_hint="orcid").send({"username": o.name, "password": o.password}, "kc-form-login")

    def ask_reset(self, m: Member) -> tuple[Browser, str]:
        """Ask for a reset; the browser that asked and the link from the mail."""
        had = self.inbox.count(m.email)
        b = self.open().link("reset-credentials").send({"username": m.name}, "kc-reset-password-form")
        return b, self.inbox.link(m.email, had)

    def add_key(self, m: Member, action: str) -> Key:
        """Save a passkey (webauthn-register-passwordless) or security key (webauthn-register) from Settings."""
        b = self.sign_in(m)
        if b.where == "otp":
            b.send({"otp": m.app.code()})
        self.open(b, kc_action=action)
        key = m.keys[action] = Key(self.base)
        assert key.register(b).where == "app", b.text
        return key

    def token(self, b: Browser) -> dict:
        r = self.http.post(f"{self.base}/realms/agora/protocol/openid-connect/token", data={
            "grant_type": "authorization_code", "client_id": "agora-web", "code": b.code, "redirect_uri": APP_URL,
            "code_verifier": b.verifier})  # type: ignore[attr-defined]
        assert r.status_code == 200, r.text
        return r.json()


# ---- what a person does at the pages -----------------------------------------------------------------------------------
def set_up_app(m: Member, b: Browser) -> Browser:
    assert b.where == "otp-setup", b.text
    m.app = App(re.search(r'name="totpSecret" value="([^"]+)"', b.page)[1],
                "sha256" if "SHA256" in b.link("mode=manual").page else "sha1")
    return b.send({"totp": m.app.code(), "userLabel": "phone"}, "kc-totp-settings-form")


def app_settings(kc: Stack, m: Member) -> dict:
    return json.loads(kc.credentials(m)["otp"]["credentialData"])


def new_password(m: Member, b: Browser) -> Browser:
    assert b.where == "new-password", b.text
    m.password += "-new"
    return b.send({"password-new": m.password, "password-confirm": m.password}, "kc-passwd-update-form")


def enter_code(m: Member, b: Browser) -> Browser:
    assert b.where == "otp", b.text
    return b.send({"otp": m.app.code()}, "kc-otp-login-form")


def recovery_codes(kc: Stack, m: Member, b: Browser | None = None) -> list[str]:
    """Make recovery codes from Settings (`b`: a browser that is signed in)."""
    b = b or kc.sign_in(m)
    kc.open(b, kc_action="CONFIGURE_RECOVERY_AUTHN_CODES")
    assert b.where == "recovery-setup", b.text
    codes = re.search(r'name="generatedRecoveryAuthnCodes" value="([^"]+)"', b.page)[1].split(",")
    assert b.send({"kcRecoveryCodesConfirmationCheck": "on"}, "kc-recovery-codes-settings-form").where == "app", b.text
    return codes
