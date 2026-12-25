#!/usr/bin/env python3
"""Bring a RUNNING realm's sign-in rules to the state of agora-realm.json (which Keycloak imports only once).

What it covers: the browser, password-reset and after-provider flows with their second-step subflows, the binding of
every identity provider to the after-provider flow, the pages after sign-in (confirm the e-mail address, set up an app,
...), the authenticator-app and passkey policies and the session lengths. Nothing else in the realm is touched: users, their credentials, clients and mail settings stay as they are.

Idempotent: a second run changes nothing. Each new step is filled in while it is still switched off and the step it
replaces is removed last, so members can sign in during the run and no moment is laxer than before it.

    deploy/test-server/security-realm.sh        # runs this together with the realm's other security settings
    KC_ADMIN_USER=... KC_ADMIN_PASSWORD=... keycloak/apply_signin.py [--container agora-keycloak-1]
    KC_ADMIN_USER=... KC_ADMIN_PASSWORD=... keycloak/apply_signin.py --check   # only say what differs (exit 1 if anything)

Talks to the admin API from inside the container (docker exec), so it needs no route to the sign-in service, and the
login never shows in a process list. Python 3 standard library only."""
from __future__ import annotations

import argparse
import http.client
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

FLOWS = {"browserFlow": "agora-browser", "resetCredentialsFlow": "agora-reset-credentials"}
AFTER_PROVIDER = "agora-post-broker"
SESSION = ("rememberMe", "ssoSessionIdleTimeout", "ssoSessionMaxLifespan", "ssoSessionIdleTimeoutRememberMe",
           "ssoSessionMaxLifespanRememberMe")
# Keycloak reads each of these as one group: what is left out of a write falls back to zero or a default.
GROUPS = ("otpPolicy", "webAuthnPolicy")
# Steps earlier versions of the realm file had, removed once their replacement is on. Anything else is only reported.
RETIRED = {"agora-reset-credentials conditional otp"}


class Answer(io.BytesIO):
    def makefile(self, *_: Any) -> Answer:  # what http.client reads an answer from
        return self


class Realm:
    """The realm's admin API; in check mode nothing is written."""

    def __init__(self, docker: list[str], container: str, port: int, realm: str, check: bool) -> None:
        self.cmd = [*docker, "exec", "-i", container, "bash", "-c", f"exec 3<>/dev/tcp/127.0.0.1/{port}; cat >&3; cat <&3"]
        self.port, self.realm, self.check, self.changes = port, realm, check, 0
        self.login = {k: os.environ.get(v, "") for k, v in (("username", "KC_ADMIN_USER"), ("password", "KC_ADMIN_PASSWORD"))}
        if not all(self.login.values()):
            sys.exit("set KC_ADMIN_USER and KC_ADMIN_PASSWORD (infra/.env)")
        self.token, self.until = "", 0.0

    def _http(self, method: str, path: str, kind: str, body: str) -> bytes:
        auth = f"Authorization: Bearer {self.token}\r\n" if self.token else ""
        data = body.encode()
        head = (f"{method} {path} HTTP/1.1\r\nHost: localhost:{self.port}\r\n{auth}Accept: application/json\r\n"
                f"Content-Type: {kind}\r\nContent-Length: {len(data)}\r\nConnection: close\r\n\r\n")
        done = subprocess.run(self.cmd, input=head.encode() + data, capture_output=True, check=False)
        if done.returncode or not done.stdout:
            sys.exit(f"the sign-in service did not answer: {done.stderr.decode().strip()}")
        answer = http.client.HTTPResponse(Answer(done.stdout))  # type: ignore[arg-type]
        answer.begin()
        text = answer.read()
        if answer.status >= 400:
            sys.exit(f"{method} {path} failed: {answer.status} {text.decode()[:300]}")
        return text

    def call(self, method: str, path: str, body: Any = None) -> bytes:
        if time.monotonic() > self.until:  # admin tokens live a minute
            self.token = ""
            form = urlencode({"grant_type": "password", "client_id": "admin-cli", **self.login})
            got = json.loads(self._http("POST", "/realms/master/protocol/openid-connect/token",
                                        "application/x-www-form-urlencoded", form))
            self.token, self.until = got["access_token"], time.monotonic() + got["expires_in"] / 2
        return self._http(method, f"/admin/realms/{self.realm}{path}", "application/json",
                          "" if body is None else json.dumps(body))

    def get(self, path: str) -> Any:
        return json.loads(self.call("GET", path))

    def write(self, what: str, method: str, path: str, body: Any = None) -> None:
        self.changes += 1
        print(f"  {'differs' if self.check else 'set'}: {what}")
        if not self.check:
            self.call(method, path, body)

    def steps(self, flow: str) -> dict[str, dict[str, Any]]:
        """The direct steps of a flow, see `labelled`."""
        rows = self.get(f"/authentication/flows/{quote(flow)}/executions")
        return labelled([r for r in rows if not r["level"]],
                        lambda r: r["displayName"] if r.get("authenticationFlow") else r["providerId"])


def labelled(rows: list[dict[str, Any]], name: Callable[[dict[str, Any]], str]) -> dict[str, dict[str, Any]]:
    """Steps in their order by provider id (a subflow: by name); the second of a kind is "<provider id> 2"."""
    seen: Counter[str] = Counter()
    out = {}
    for r in sorted(rows, key=lambda r: r["priority"]):
        seen[name(r)] += 1
        out[name(r) + (f" {seen[name(r)]}" if seen[name(r)] > 1 else "")] = r
    return out


def sync_flow(kc: Realm, want: dict[str, Any], alias: str) -> None:
    path = f"/authentication/flows/{quote(alias)}/executions"
    steps = labelled(want["flows"][alias]["authenticationExecutions"], lambda s: s.get("flowAlias") or s["authenticator"])
    have = kc.steps(alias)
    missing = [label for label in steps if label not in have]
    for label in missing:  # a new step starts switched off
        if sub := steps[label].get("flowAlias"):
            flow = want["flows"][sub]
            kc.write(f"{alias}: new subflow {sub}", "POST", f"{path}/flow",
                     {"alias": sub, "description": flow["description"], "type": flow["providerId"]})
        else:
            kc.write(f"{alias}: new step {label}", "POST", f"{path}/execution", {"provider": steps[label]["authenticator"]})
    if missing:
        if kc.check:
            return
        have = kc.steps(alias)
    for label, s in steps.items():
        if sub := s.get("flowAlias"):
            sync_flow(kc, want, sub)
        if cfg := s.get("authenticatorConfig"):
            sync_config(kc, f"{alias}: {label}", have[label], cfg, want["configs"][cfg])
    if missing and not kc.check:
        have = kc.steps(alias)  # the settings just written are part of a step
    for label, s in steps.items():
        now = have[label]
        if (now["requirement"], now["priority"]) != (s["requirement"], s["priority"]):
            kc.write(f"{alias}: {label} is {s['requirement']}, place {s['priority']}", "PUT", path,
                     {**now, "requirement": s["requirement"], "priority": s["priority"]})
    for extra in sorted(set(have) - set(steps)):
        if extra in RETIRED:
            kc.write(f"{alias}: {extra} removed", "DELETE", f"/authentication/executions/{have[extra]['id']}")
        else:
            print(f"  note: {alias} has a step this file does not know, left alone: {extra}")


def sync_config(kc: Realm, what: str, step: dict[str, Any], alias: str, config: dict[str, str]) -> None:
    if cid := step.get("authenticationConfig"):
        now = kc.get(f"/authentication/config/{cid}")
        if now.get("config") != config:
            kc.write(f"{what} settings", "PUT", f"/authentication/config/{cid}", {**now, "config": config})
    else:
        kc.write(f"{what} settings", "POST", f"/authentication/executions/{step['id']}/config",
                 {"alias": alias, "config": config})


def sync_pages(kc: Realm, pages: list[dict[str, Any]]) -> None:
    """The pages shown after sign-in (confirm the e-mail address, set up an app, ...). Pages this file does not name stay."""
    have = {p["alias"]: p for p in kc.get("/authentication/required-actions")}
    for page in pages:
        alias = page["alias"]
        if alias not in have:
            kc.write(f"new page {alias}", "POST", "/authentication/register-required-action",
                     {"providerId": page["providerId"], "name": page["name"]})
            if kc.check:
                continue
            have[alias] = kc.get(f"/authentication/required-actions/{alias}")
        rules = {k: page[k] for k in ("enabled", "defaultAction", "priority")}
        if any(have[alias].get(k) != v for k, v in rules.items()):
            kc.write(f"page {alias}: {rules}", "PUT", f"/authentication/required-actions/{alias}", {**have[alias], **rules})


def apply(kc: Realm, file: dict[str, Any]) -> None:
    want = {"flows": {f["alias"]: f for f in file["authenticationFlows"]},
            "configs": {c["alias"]: c["config"] for c in file["authenticatorConfig"]}}
    aliases = {f["alias"] for f in kc.get("/authentication/flows")}
    absent = [a for a in (*FLOWS.values(), AFTER_PROVIDER) if a not in aliases]
    if absent:
        sys.exit(f"this realm has no flow {', '.join(absent)}: it was imported before the chat and feed gate. "
                 "Follow keycloak/README.md, \"Running servers\", first.")
    for alias in (*FLOWS.values(), AFTER_PROVIDER):
        sync_flow(kc, want, alias)
    sync_pages(kc, file["requiredActions"])
    now = kc.get("")
    differs = {k: v for k, v in file.items() if k.startswith((*GROUPS, *SESSION)) and now.get(k) != v}
    differs |= {k: v for k, v in FLOWS.items() if now.get(k) != v}
    if differs:
        kc.write(", ".join(f"{k}={v}" for k, v in differs.items()), "PUT", "",
                 {k: v for k, v in now.items() if k.startswith(GROUPS)} | differs)
    for idp in kc.get("/identity-provider/instances"):
        if idp.get("postBrokerLoginFlowAlias") != AFTER_PROVIDER:
            kc.write(f"{idp['alias']}: second step after sign-in", "PUT",
                     f"/identity-provider/instances/{idp['alias']}", {**idp, "postBrokerLoginFlowAlias": AFTER_PROVIDER})


def main() -> int:
    p = argparse.ArgumentParser(description="Bring a running realm's sign-in rules to the state of agora-realm.json.")
    p.add_argument("--container", default="agora-keycloak-1")
    p.add_argument("--port", type=int, default=8080, help="inside the container")
    p.add_argument("--realm", default="agora")
    p.add_argument("--file", type=Path, default=Path(__file__).with_name("agora-realm.json"))
    p.add_argument("--check", action="store_true", help="change nothing; exit 1 if the realm differs")
    a = p.parse_args()
    docker = shlex.split(os.environ.get("AGORA_DOCKER", "sudo docker" if shutil.which("sudo") else "docker"))
    kc = Realm(docker, a.container, a.port, a.realm, a.check)
    apply(kc, json.loads(a.file.read_text()))
    print(f"sign-in rules of realm {a.realm}: " + (f"{kc.changes} difference(s)" if a.check else
                                                   f"{kc.changes} change(s) made" if kc.changes else "already up to date"))
    return 1 if a.check and kc.changes else 0


if __name__ == "__main__":
    sys.exit(main())
