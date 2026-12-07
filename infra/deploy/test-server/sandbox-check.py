"""Live Neutral Ground walk through the public API (test server only; stdlib only). Run by sandbox-check.sh, which
creates two fresh Keycloak members and passes them in the environment (the password is never printed).

Ada (admin of group A) opens a Neutral Ground with Bea (admin of group B); Bea accepts (the ground is provisioned by
the execution worker); each loads one sealed input; Ada runs a job in a sandbox container; the job reports what it
could reach; both admins sign the output; Ada reads it; Ada wipes the ground. Exits non-zero on any failure.
"""
from __future__ import annotations

import base64
import hashlib
import html
import http.cookiejar
import json
import os
import re
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request

API, KC, APP = os.environ["CHECK_API"], os.environ["CHECK_KC"], os.environ["CHECK_APP"]
PASSWORD = os.environ["CHECK_PASSWORD"]

# Runs inside the sandbox container. Everything it learns goes to /out/result.json (the only way out).
JOB = r"""
import json, os, socket
r = {"uid": os.getuid(), "interfaces": sorted(os.listdir("/sys/class/net"))}
def attempt(name, fn):
    try:
        fn(); r[name] = "REACHED"
    except Exception as e:
        r[name] = "blocked: " + type(e).__name__
attempt("tcp_1.1.1.1:443", lambda: socket.create_connection(("1.1.1.1", 443), timeout=3).close())
attempt("dns_example.com", lambda: socket.getaddrinfo("example.com", 443))
attempt("tcp_api_host", lambda: socket.create_connection(("api", 8000), timeout=3).close())
attempt("write_root_fs", lambda: open("/etc/agora-probe", "w").write("x"))
attempt("write_input", lambda: open("/in/a/numbers.csv", "a").write("x"))
a = [int(x) for x in open("/in/a/numbers.csv").read().split(",")]
b = [int(x) for x in open("/in/b/weights.csv").read().split(",")]
r["weighted_sum"] = sum(x * y for x, y in zip(a, b))
json.dump(r, open("/out/result.json", "w"), sort_keys=True)
"""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # noqa: ANN002, ANN003
        return None


def login(username: str) -> str:
    """Authorization code + PKCE against the agora-web client, as the browser does. Returns an access token."""
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), NoRedirect)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    redirect = f"{APP}/"
    q = urllib.parse.urlencode({"client_id": "agora-web", "response_type": "code", "scope": "openid",
                                "redirect_uri": redirect, "state": secrets.token_hex(8),
                                "code_challenge": challenge, "code_challenge_method": "S256"})
    page = opener.open(f"{KC}/realms/agora/protocol/openid-connect/auth?{q}").read().decode()
    action = html.unescape(re.search(r'<form[^>]*id="kc-form-login"[^>]*action="([^"]+)"', page).group(1))
    data = urllib.parse.urlencode({"username": username, "password": PASSWORD, "credentialId": ""}).encode()
    try:
        opener.open(action, data)
        raise SystemExit(f"login for {username} did not redirect (wrong password or a required action)")
    except urllib.error.HTTPError as e:
        if e.code not in (302, 303):
            raise
        loc = e.headers["Location"]
    code = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)["code"][0]
    tok = urllib.request.urlopen(f"{KC}/realms/agora/protocol/openid-connect/token", urllib.parse.urlencode(
        {"grant_type": "authorization_code", "client_id": "agora-web", "code": code, "redirect_uri": redirect,
         "code_verifier": verifier}).encode()).read()
    return json.loads(tok)["access_token"]


def call(token: str, method: str, path: str, body: object = None, raw: bytes | None = None) -> object:
    data, headers = None, {"Authorization": f"Bearer {token}"}
    if raw is not None:
        data, headers["Content-Type"] = raw, "application/octet-stream"
    elif body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    req = urllib.request.Request(f"{API}/v1{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            out = r.read()
            return json.loads(out) if r.headers.get_content_type() == "application/json" else out
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{method} {path} -> HTTP {e.code}: {e.read()[:500].decode(errors='replace')}") from None


def step(msg: str) -> None:
    print(f"- {msg}", flush=True)


def main() -> None:
    ada, bea = login(os.environ["CHECK_ADA"]), login(os.environ["CHECK_BEA"])
    step("signed in two fresh members through Keycloak (PKCE)")
    for t in (ada, bea):
        call(t, "GET", "/account/me")
        call(t, "POST", "/account/confirm-age", {"birth_date": "1990-01-01"})
    ga = call(ada, "POST", "/groups", {"name": "Sandbox check A"})["id"]
    gb = call(bea, "POST", "/groups", {"name": "Sandbox check B"})["id"]
    s = call(ada, "POST", "/neutralground/sessions", {"group_a_id": ga, "group_b_id": gb,
                                                      "purpose": "sandbox-check", "ttl_days": 1})
    sid = s["session_id"]
    s = call(bea, "POST", f"/neutralground/sessions/{sid}/accept")
    step(f"session {sid}: status={s['status']} provider={s.get('provider')} attested={s.get('attested')}")
    if s["status"] != "open":
        raise SystemExit("the ground was not provisioned")
    a_bytes, b_bytes = b"1,2,3,4", b"10,20,30,40"
    for tok, gid, name, data in ((ada, ga, "numbers.csv", a_bytes), (bea, gb, "weights.csv", b_bytes)):
        call(tok, "POST", f"/neutralground/sessions/{sid}/manifest",
             {"group_id": gid, "items": [{"name": name, "sha256": hashlib.sha256(data).hexdigest()}]})
        call(tok, "POST", f"/neutralground/sessions/{sid}/inputs?" + urllib.parse.urlencode(
            {"group_id": gid, "name": name}), raw=data)
    step("each side sealed and staged one input")
    run = call(ada, "POST", f"/neutralground/sessions/{sid}/runs",
               {"command": ["python", "-I", "-c", JOB], "summary": "sandbox-check", "timeout_s": 60})
    step(f"run {run['run_id']}: status={run['status']} exit={run['exit_code']} {run['duration_ms']} ms "
         f"info={json.dumps(run.get('info'))}")
    if run["status"] != "succeeded" or not run["outputs"]:
        raise SystemExit("the sandbox job did not succeed")
    out = run["outputs"][0]
    call(ada, "POST", f"/neutralground/exports/{out['export_id']}/sign")
    e = call(bea, "POST", f"/neutralground/exports/{out['export_id']}/sign")
    step(f"export {out['name']} signed by both groups: {e['status']}")
    content = call(ada, "GET", f"/neutralground/exports/{out['export_id']}/content")
    result = json.loads(content)
    print(json.dumps(result, indent=2, sort_keys=True))
    w = call(ada, "POST", f"/neutralground/sessions/{sid}/wipe")
    step(f"wiped: status={w['status']} seal={w.get('wipe_seal_id')}")
    bad = [k for k, v in result.items() if v == "REACHED"]
    ok = (not bad and result["interfaces"] == ["lo"] and result["uid"] == 65534 and result["weighted_sum"] == 300
          and hashlib.sha256(content).hexdigest() == out["sha256"])
    print("SANDBOX CHECK " + ("PASSED" if ok else f"FAILED (reached: {bad})"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
