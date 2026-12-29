#!/usr/bin/env python3
"""Switch "Sign in with Google" on or off on a RUNNING server. Run it on the server itself; nothing is rebuilt.

    python3 infra/keycloak/google_signin.py            # say what is set now, and the redirect address Google needs
    python3 infra/keycloak/google_signin.py on         # asks for the client ID and the client secret, then switches it on
    python3 infra/keycloak/google_signin.py off        # hides the button; accounts and their Google connection stay

`on` first puts the rules in place that make it safe (infra/keycloak/README.md, "Google sign-in"), then the client, then
shows the button; a second run changes only what differs. The secret is typed at a hidden prompt, goes to this server's
sign-in service and infra/.env (mode 600), and is never printed. Before anything is changed, Google is asked once whether
it knows the client ID and secret. Python 3 standard library only, Linux and macOS."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import shlex
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_signin import AFTER_PROVIDER, Realm, sync_flow, sync_pages

FIRST_SIGNIN = "agora-first-broker"
PAGES = ("VERIFY_EMAIL", "idp_link")
IDP = "/identity-provider/instances/google"
CLIENT_ID = re.compile(r"\d+-[a-z0-9]+\.apps\.googleusercontent\.com")
LINK_EVENTS = ("IDENTITY_PROVIDER_LINK_ACCOUNT", "FEDERATED_IDENTITY_LINK")
TOKEN_URL = "https://oauth2.googleapis.com/token"


# ---- infra/.env --------------------------------------------------------------------------------------------------------
def read_env(path: Path) -> dict[str, str]:
    pairs = (line.split("=", 1) for line in path.read_text().splitlines() if "=" in line and not line.startswith("#"))
    return {k.strip(): v.strip() for k, v in pairs}


def write_env(path: Path, new: dict[str, str]) -> None:
    """Replace or add settings; every other line stays. Written next to the file and moved over it in one step."""
    left, lines = dict(new), []
    for line in path.read_text().splitlines():
        key = line.split("=", 1)[0]
        if key in new and "=" in line:
            if key in left:
                lines.append(f"{key}={left.pop(key)}")
            continue
        lines.append(line)
    lines += [f"{k}={v}" for k, v in left.items()]
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".env.")  # mode 600 from the start
    try:
        with os.fdopen(fd, "w") as f:
            f.write("\n".join(lines) + "\n")
        old = path.stat()
        if os.geteuid() == 0:
            os.chown(tmp, old.st_uid, old.st_gid)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def redirect_uri(env: dict[str, str], realm: str) -> str:
    host = f"{env.get('AGORA_HOST_PREFIX', '')}id.{env['DOMAIN']}"
    return f"{env.get('PUBLIC_SCHEME') or 'https'}://{host}/realms/{realm}/broker/google/endpoint"


# ---- the client ---------------------------------------------------------------------------------------------------------
def ask(env: dict[str, str]) -> tuple[str, str]:
    """The client ID and secret, from the keyboard (or two lines on standard input). Enter keeps what is set."""
    old_id, old_secret = env.get("GOOGLE_CLIENT_ID", ""), env.get("GOOGLE_CLIENT_SECRET", "")
    kept = " (Enter keeps the one that is set)"
    has = bool(CLIENT_ID.fullmatch(old_id)) and old_secret not in ("", "PLACEHOLDER")
    tty = sys.stdin.isatty()
    cid = (input(f"Client ID{kept if has else ''}: ") if tty else sys.stdin.readline()).strip()
    if not cid and has:
        cid = old_id
    if not CLIENT_ID.fullmatch(cid):
        sys.exit("That is not a Google client ID. It looks like 1234567890-abc123.apps.googleusercontent.com. Nothing was changed.")
    keep_secret = has and cid == old_id
    label = f"Client secret, not shown while you type or paste{kept if keep_secret else ''}: "
    secret = (getpass.getpass(label) if tty else sys.stdin.readline()).strip()
    if not secret and keep_secret:
        secret = old_secret
    if not re.fullmatch(r"[A-Za-z0-9_\-]{16,128}", secret):
        sys.exit("That is not a Google client secret (letters, digits, - and _; usually starts with GOCSPX-). Nothing was changed.")
    return cid, secret


def google_knows(cid: str, secret: str, redirect: str, url: str = "") -> bool | None:
    """Ask Google's token address to trade a made-up code: a wrong ID or secret answers invalid_client, a right one gets
    past that and complains about the code. None = Google could not be asked."""
    form = urlencode({"grant_type": "authorization_code", "code": "agora-setup-check", "client_id": cid,
                      "client_secret": secret, "redirect_uri": redirect}).encode()
    try:
        with urllib.request.urlopen(url or os.environ.get("AGORA_GOOGLE_TOKEN_URL") or TOKEN_URL, form, timeout=15):
            return True
    except urllib.error.HTTPError as exc:
        try:
            error = json.loads(exc.read()).get("error")
        except ValueError:
            return None
        return False if error in ("invalid_client", "unauthorized_client") else True if error else None
    except OSError:
        return None


# ---- the sign-in service --------------------------------------------------------------------------------------------------
def prepare(kc: Realm, file: dict[str, Any]) -> None:
    """The rules around an outside sign-in, before the button shows: the second step after it, and connecting to an
    existing account only by signing in to that account."""
    want = {"flows": {f["alias"]: f for f in file["authenticationFlows"]},
            "configs": {c["alias"]: c["config"] for c in file["authenticatorConfig"]}}
    have = {f["alias"] for f in kc.get("/authentication/flows")}
    if AFTER_PROVIDER not in have:
        sys.exit("This server's sign-in service was set up before the chat and feed gate. "
                 "Follow infra/keycloak/README.md, \"Running servers\", first. Nothing was changed.")
    if FIRST_SIGNIN not in have:
        kc.write(f"new flow {FIRST_SIGNIN}", "POST", "/authentication/flows", {
            k: want["flows"][FIRST_SIGNIN][k] for k in ("alias", "description", "providerId", "topLevel", "builtIn")})
    if FIRST_SIGNIN in have or not kc.check:
        sync_flow(kc, want, FIRST_SIGNIN)
    sync_flow(kc, want, AFTER_PROVIDER)
    sync_pages(kc, [p for p in file["requiredActions"] if p["alias"] in PAGES])
    # Members are told when an outside account starts to sign them in (Agora reads these events).
    kept = kc.get("/events/config").get("enabledEventTypes") or []
    if missing := [t for t in LINK_EVENTS if t not in kept]:
        kc.write("notice of connected accounts", "PUT", "", {"enabledEventTypes": [*kept, *missing]})


def provider(kc: Realm) -> dict[str, Any] | None:
    return next((p for p in kc.get("/identity-provider/instances") if p["alias"] == "google"), None)


def connect(kc: Realm, file: dict[str, Any], cid: str, secret: str) -> None:
    want = json.loads(json.dumps(next(p for p in file["identityProviders"] if p["alias"] == "google")))
    want["config"] |= {"clientId": cid, "clientSecret": secret}
    now = provider(kc)
    if now is None:
        kc.write("Google added (still hidden)", "POST", "/identity-provider/instances", {**want, "enabled": False})
        now = {"enabled": False}
    # The service never tells the secret it has, so the client is always written; the other settings go with it.
    kc.write("Google client and settings", "PUT", IDP, {**now, **want, "enabled": now["enabled"]})
    have = {m["name"]: m for m in kc.get(f"{IDP}/mappers")}
    for m in (m for m in file["identityProviderMappers"] if m["identityProviderAlias"] == "google"):
        old = have.get(m["name"])
        if old is None:
            kc.write(f"rule {m['name']}", "POST", f"{IDP}/mappers", m)
        elif old["config"] != m["config"]:
            kc.write(f"rule {m['name']}", "PUT", f"{IDP}/mappers/{old['id']}", {**old, **m})
    switch(kc, True)


def switch(kc: Realm, on: bool) -> None:
    now = provider(kc)
    if now and now["enabled"] != on:
        # "**********" for the secret (what the service answers) means: keep it.
        kc.write(f"Google sign-in {'on' if on else 'off'}", "PUT", IDP, {**now, "enabled": on})


def status(kc: Realm, redirect: str) -> None:
    now = provider(kc)
    ready = bool(now) and bool(CLIENT_ID.fullmatch(now["config"].get("clientId", "")))
    print(f"Google sign-in is {'ON' if ready and now and now['enabled'] else 'OFF'}"
          f"{'' if ready else ' (no Google client has been entered yet)'}.")
    print(f"Authorized redirect URI to enter at Google, exactly:\n  {redirect}")


def main() -> int:
    here = Path(__file__).resolve().parent
    p = argparse.ArgumentParser(description="Switch \"Sign in with Google\" on or off on a running server.")
    p.add_argument("what", nargs="?", choices=("status", "on", "off"), default="status")
    p.add_argument("--env-file", type=Path, default=here.parent / ".env")
    p.add_argument("--container", default="agora-keycloak-1")
    p.add_argument("--port", type=int, default=8080, help="inside the container")
    p.add_argument("--realm", default="agora")
    p.add_argument("--file", type=Path, default=here / "agora-realm.json")
    p.add_argument("--skip-google-check", action="store_true", help="do not ask Google whether it knows the client")
    a = p.parse_args()
    try:
        env = read_env(a.env_file)
        if not os.access(a.env_file, os.W_OK):
            raise PermissionError
    except FileNotFoundError:
        sys.exit(f"{a.env_file} not found. Run this on the server, in Agora's folder.")
    except PermissionError:
        sys.exit(f"{a.env_file} belongs to another user: run the same command with sudo in front.")
    os.environ.update({k: env.get(k, "") for k in ("KC_ADMIN_USER", "KC_ADMIN_PASSWORD")})
    docker = shlex.split(os.environ.get("AGORA_DOCKER", "docker" if not shutil.which("sudo") or os.geteuid() == 0 else "sudo docker"))
    kc = Realm(docker, a.container, a.port, a.realm, check=False)
    redirect = redirect_uri(env, a.realm)
    if a.what == "status":
        status(kc, redirect)
        return 0
    if a.what == "off":
        switch(kc, False)
        write_env(a.env_file, {"GOOGLE_SIGNIN": "0"})
        print("Google sign-in is OFF. Members who only used Google can still get in with \"Forgot password?\".")
        return 0
    file = json.loads(a.file.read_text())
    cid, secret = ask(env)
    known = None if a.skip_google_check else google_knows(cid, secret, redirect)
    if known is False:
        sys.exit("Google does not know this client ID and secret together. Copy both again. Nothing was changed.")
    print("Google recognises the client." if known else "Could not ask Google about the client; going on.")
    prepare(kc, file)
    connect(kc, file, cid, secret)
    write_env(a.env_file, {"GOOGLE_CLIENT_ID": cid, "GOOGLE_CLIENT_SECRET": secret, "GOOGLE_SIGNIN": "1"})
    print(f"Google sign-in is ON. If Google says redirect_uri_mismatch, this must be on its list, exactly:\n  {redirect}")
    print("The sign-in page shows the button now. The web app's own button appears once its container is started again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
