"""The real API for `web/e2e/launch.live.mjs` (scripts/launch_walk.sh), exactly as it is released (launch manifest, no
developer sign-in, invite-only), with stand-ins for what is not Agora: the sign-in server, the feed and chat engines and
the mail relay. Never for deployment: it refuses any database not named launch_walk* and any environment but dev.

Two servers in one process: the API on --port, the stand-ins on --engine-port. The worker's jobs run in a thread here,
so they see the same stand-ins. Control routes, on the engine port and used only by the walk:
    GET  /walk/mail?to=      e-mails sent to that address, oldest first
    POST /walk/job {name}    run one periodic job now; answers its status
    POST /walk/staff {email} what a server administrator does: this sign-in gets the admin and moderator roles
    POST /walk/signin {expires_in}      how long new access tokens last
    POST /walk/end-sessions {email}     the sign-in server ends every session of that person
    POST /walk/sql {statement}          one statement (to move a stored date into the past)
    GET  /walk/chat?name=    the members and messages of a chat channel or conversation, as the engine holds them
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import logging
import secrets
import threading
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

import jwt
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Body, FastAPI, Form, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy import text, update
from sqlalchemy.engine import make_url

from agora.core import bridge
from agora.core.config import get_settings
from agora.core.db import session_factory
from agora.core.ids import new_id, utcnow

REALM = "/realms/agora/protocol/openid-connect"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkqPpfDwAEfgHwkDhXkAAAAABJRU5ErkJggg==")


def page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(f"<!doctype html><html lang=en><title>{title}</title><meta name=viewport content='width=device-width'>"
                        f"<h1>{title}</h1>{body}</html>")


class SignIn:
    """A small OpenID Connect provider with the realm's rules that matter to Agora: PKCE, 5-minute access tokens,
    single-use refresh tokens, an SSO cookie, and a second factor for staff."""

    def __init__(self) -> None:
        self.people: dict[str, dict[str, Any]] = {}  # e-mail -> {sub, name, password, roles}
        self.sessions: dict[str, dict[str, Any]] = {}  # session id -> {email, auth_time, last}
        self.codes: dict[str, dict[str, Any]] = {}
        self.refresh: dict[str, str] = {}  # refresh token -> session id
        self.expires_in = 300

    def start(self, email: str) -> str:
        sid = secrets.token_hex(12)
        self.sessions[sid] = {"email": email, "auth_time": int(time.time()), "last": time.time()}
        return sid

    def tokens(self, sid: str, client: str) -> dict[str, Any]:
        s = self.sessions[sid]
        who, now = self.people[s["email"]], int(time.time())
        s["last"] = time.time()
        claims = {"iss": get_settings().oidc_issuer, "aud": [get_settings().oidc_audience], "azp": client, "sub": who["sub"],
                  "sid": sid, "iat": now, "exp": now + self.expires_in, "auth_time": s["auth_time"], "email": s["email"],
                  "email_verified": True, "name": who["name"], "preferred_username": s["email"].split("@")[0],
                  "realm_access": {"roles": who["roles"]}, "amr": ["pwd", "otp"] if who["roles"] else ["pwd"]}
        rt = secrets.token_urlsafe(32)
        self.refresh[rt] = sid
        signed = jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": "walk"})
        return {"access_token": signed, "id_token": jwt.encode({**claims, "aud": client}, KEY, algorithm="RS256", headers={"kid": "walk"}),
                "refresh_token": rt, "expires_in": self.expires_in, "refresh_expires_in": 1800, "token_type": "Bearer"}

    def end(self, sid: str) -> None:
        self.sessions.pop(sid, None)
        self.refresh = {k: v for k, v in self.refresh.items() if v != sid}

    def email_of(self, sub: str) -> str:
        return next((e for e, p in self.people.items() if p["sub"] == sub), "")


class Chat(bridge.FakeChatBridge):
    """Messages carry the real time, as the chat server's do."""

    def _append(self, cid, topic, content, sender):  # noqa: ANN001, ANN202 -- the fake's own signature
        mid = super()._append(cid, topic, content, sender)
        self.messages[cid][-1]["timestamp"] = time.time()
        return mid


class SignInAdmin:
    """What the API may ask the sign-in server (security/keycloak.py KeycloakAdminLike), on the same people."""

    def __init__(self, idp: SignIn) -> None:
        self.idp, self.roles = idp, {}

    def list_sessions(self, sub: str) -> list[dict[str, Any]]:
        email = self.idp.email_of(sub)
        return [{"id": i, "start": s["auth_time"] * 1000, "last_access": int(s["last"] * 1000), "clients": ["agora-web"]}
                for i, s in self.idp.sessions.items() if s["email"] == email]

    def delete_session(self, session_id: str) -> None:
        self.idp.end(session_id)

    def logout_all(self, sub: str) -> None:
        for s in self.list_sessions(sub):
            self.idp.end(s["id"])

    def list_credentials(self, sub: str) -> list[dict[str, Any]]:
        return [{"type": "password", "created": int(time.time() * 1000)}] if self.idp.email_of(sub) else []

    def list_events(self, date_from: str, first: int, max_results: int) -> list[dict[str, Any]]:
        return []

    def delete_user(self, sub: str) -> None:
        self.logout_all(sub)
        self.idp.people.pop(self.idp.email_of(sub), None)

    def has_realm_role(self, sub: str, role: str) -> bool:
        return role in self.roles.get(sub, set())

    def set_realm_role(self, sub: str, role: str, on: bool) -> bool:
        have = self.roles.setdefault(sub, set())
        if on == (role in have):
            return False
        (have.add if on else have.discard)(role)
        return True


class Feed(bridge.FakeSocialBridge):
    """The development feed, with real times, paging, reposts in followers' timelines and a consent page."""

    def __init__(self, base: str) -> None:
        super().__init__()
        self.base = base

    def authorize_url(self, state, code_challenge, redirect_uri):
        return f"{self.base}/oauth/authorize?" + urlencode({"state": state, "redirect_uri": redirect_uri})

    def post_status(self, account_id, text, visibility="public", in_reply_to=None):
        sid = super().post_status(account_id, text, visibility, in_reply_to)
        self.get_status(sid).update(created_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"), url=f"{self.base}/post/{sid}")
        return sid

    def _page(self, items, limit, max_id):
        ids = [str(i.get("timeline_id") or i["id"]) for i in items]
        return items[ids.index(max_id) + 1 if max_id in ids else 0:][:limit]

    def home_timeline(self, account_id, limit=40, max_id=None):
        mine = self.follows.get(account_id, set()) | {account_id}
        out: list[dict[str, Any]] = []
        for s in reversed(self.statuses):
            boost = next((b for b in self.reblogged_by.get(s["id"], ()) if b in mine and b != s["account_id"]), None)
            if not self._visible(s, account_id):
                continue
            if s["account_id"] in mine and (not s.get("in_reply_to") or s["account_id"] == account_id):
                out.append(self._as(s, account_id))
            elif boost:
                out.append({**self._as(s, account_id), "boosted_by_account_id": boost, "timeline_id": f"b-{s['id']}"})
        return self._page(out, limit, max_id)

    def public_timeline(self, limit=40, max_id=None, as_account=None):
        return self._page([s for s in reversed(self.statuses) if s.get("visibility") == "public" and not s.get("in_reply_to")], limit, max_id)

    def upload_media(self, account_id, data, filename, mime, description):
        out = super().upload_media(account_id, data, filename, mime, description)
        url = f"{self.base}/media/{out['id']}"
        self.media[out["id"]].update(url=url, preview_url=url)
        return {**out, "url": url, "preview_url": url}


def signin_routes(app: FastAPI, idp: SignIn, admin: SignInAdmin) -> None:
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())) | {"kid": "walk", "alg": "RS256", "use": "sig"}

    def back(q: dict[str, str], sid: str) -> RedirectResponse:
        code = secrets.token_urlsafe(24)
        idp.codes[code] = {"sid": sid, "challenge": q.get("code_challenge", ""), "redirect_uri": q["redirect_uri"]}
        r = RedirectResponse(f"{q['redirect_uri']}?{urlencode({'code': code, 'state': q.get('state', '')})}", status_code=303)
        r.set_cookie("sso", sid, httponly=True, samesite="lax", path="/")
        return r

    @app.get(REALM + "/certs")
    def certs() -> dict[str, Any]:
        return {"keys": [jwk]}

    @app.get(REALM + "/auth")
    def auth(request: Request) -> Response:
        q = dict(request.query_params)
        sid = request.cookies.get("sso", "")
        if sid in idp.sessions and q.get("prompt") != "login":
            return back(q, sid)
        ask = html.escape(json.dumps(q))
        field = "<p><label>{0} <input name={1} type={2} id={1}></label>"
        return page("Sign in", f"<form method=post><input type=hidden name=q value='{ask}'>" + field.format("E-mail", "email", "email")
                    + field.format("Password", "password", "password") + field.format("Your name (new here)", "name", "text")
                    + "<p><button name=do value=signin>Sign in</button> <button name=do value=register>Create account</button></form>")

    @app.post(REALM + "/auth")
    def auth_post(q: str = Form(), email: str = Form(), password: str = Form(), name: str = Form(""), do: str = Form()) -> Response:
        email = email.strip().lower()
        who = idp.people.get(email)
        if do == "register" and who is None:
            who = idp.people[email] = {"sub": f"kc-{secrets.token_hex(8)}", "name": name or email.split("@")[0], "password": password, "roles": []}
        if who is None or who["password"] != password:
            return page("Sign in", "<p role=alert>Wrong e-mail or password.</p>")
        return back(json.loads(q), idp.start(email))

    @app.post(REALM + "/token")
    def token(grant_type: str = Form(), client_id: str = Form(), code: str = Form(""), code_verifier: str = Form(""),
              redirect_uri: str = Form(""), refresh_token: str = Form("")) -> Response:
        if grant_type == "refresh_token":
            sid = idp.refresh.pop(refresh_token, "")
        else:
            c = idp.codes.pop(code, None) or {}
            got = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest()).rstrip(b"=").decode()
            sid = c.get("sid", "") if c.get("challenge") == got and c.get("redirect_uri") == redirect_uri else ""
        if sid not in idp.sessions:
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        return JSONResponse(idp.tokens(sid, client_id))

    @app.get(REALM + "/logout")
    def logout(request: Request, post_logout_redirect_uri: str = "") -> Response:
        idp.end(request.cookies.get("sso", ""))
        r = RedirectResponse(post_logout_redirect_uri or "/", status_code=303)
        r.delete_cookie("sso")
        return r


def engine_routes(app: FastAPI, idp: SignIn, feed: Feed) -> None:
    @app.get("/oauth/authorize")
    def consent(request: Request, state: str, redirect_uri: str) -> Response:
        sid = request.cookies.get("sso", "")
        if sid not in idp.sessions:
            return page("Sign in first", "")
        email, code = idp.sessions[sid]["email"], secrets.token_urlsafe(16)
        known = next((i["account_id"] for i in feed.link_identities.values() if i["email"] == email and "account_id" in i), None)
        feed.link_identities[code] = {"email": email, "account_id": known or new_id("ma"), "username": email.split("@")[0]}
        return page("Connect your feed", f"<p><a href='{html.escape(redirect_uri)}?{urlencode({'state': state, 'code': code})}'>Allow</a>"
                    f"<p><a href='{html.escape(redirect_uri)}?{urlencode({'state': state, 'error': 'access_denied'})}'>Deny</a>")

    @app.get("/media/{media_id}")
    def media(media_id: str) -> Response:
        m = feed.media.get(media_id)
        if m is None:
            raise HTTPException(404)
        return Response(m["data"] or PNG, media_type="image/png" if m["data"][:4] == b"\x89PNG" else "image/jpeg")

    @app.get("/chat{rest:path}")
    def chat_page(rest: str) -> Response:
        return page("Chat", "<p>The chat opens here.</p>")


def walk_routes(app: FastAPI, idp: SignIn, chat: bridge.FakeChatBridge) -> None:
    from agora.modules.waitlist import mailer

    box = mailer.FakeSender()
    mailer.set_sender(box)

    @app.get("/walk/mail")
    def mail(to: str) -> list[dict[str, str]]:
        return [{"subject": m.subject, "text": m.text} for m in box.sent if m.to.lower() == to.lower()]

    @app.post("/walk/job")
    def job(name: str = Body(embed=True)) -> dict[str, str]:
        from agora.core.models import JobRun
        from agora.jobs import all_jobs
        from agora.worker import run_job

        todo = next((j for j in all_jobs() if j.name == name), None)
        if todo is None:
            raise HTTPException(404, "no such job")
        for _ in range(20):  # the worker thread may hold it just now
            with session_factory()() as db:
                db.execute(update(JobRun).where(JobRun.name == name).values(last_started_at=None))
                db.commit()
            status = run_job(todo, utcnow(), "walk")
            if status != "skipped":
                break
            time.sleep(0.2)
        return {"status": status}

    @app.post("/walk/staff")
    def staff(email: str = Body(embed=True)) -> dict[str, bool]:
        who = idp.people.setdefault(email, {"sub": f"kc-{secrets.token_hex(8)}", "name": "Stella Reyes", "password": "walk-only-1", "roles": []})
        who["roles"] = ["admin", "moderator"]
        return {"ok": True}

    @app.post("/walk/signin")
    def signin(expires_in: int = Body(embed=True)) -> dict[str, bool]:
        idp.expires_in = expires_in
        return {"ok": True}

    @app.post("/walk/end-sessions")
    def end_sessions(email: str = Body(embed=True)) -> dict[str, int]:
        gone = [i for i, s in idp.sessions.items() if s["email"] == email]
        for i in gone:
            idp.end(i)
        return {"ended": len(gone)}

    @app.post("/walk/sql")
    def sql(statement: str = Body(embed=True)) -> list[Any]:
        with session_factory()() as db:
            res = db.execute(text(statement))
            rows = [[str(c) for c in r] for r in res] if res.returns_rows else [res.rowcount]
            db.commit()
        return rows

    @app.get("/walk/chat")
    def chat_state(name: str) -> dict[str, Any]:
        cid = next((c for c, ch in chat.channels.items() if name in (c, ch.get("name"))), "")
        if not cid:
            raise HTTPException(404)
        return {"id": cid, "members": chat.channels[cid].get("members", []), "messages": [m["content"] for m in chat.messages.get(cid, [])]}


def papers() -> None:
    """The literature index the profile import reads: one author page with two papers."""
    from agora.modules.integrations.clients_more import FakeClient, set_client

    works = [{"external_id": f"W90000000{i}", "title": title, "abstract": abstract, "doi": f"10.5555/walk.{i}", "year": 2020 + i,
              "topics": [{"name": "Soil fungi", "field": "Ecology"}]} for i, (title, abstract) in enumerate([
                  ("Fungal networks under repeated drought", "How soil fungi carry water between plants when the soil dries out."),
                  ("Measuring hyphal connectivity in field soils", "A field method to count living links in fungal networks.")])]
    author = {"id": "A5000000001", "display_name": "Ada Quill", "works_count": 2, "institution": "Example University", "topics": ["Soil fungi"]}
    set_client("openalex", FakeClient(works={"*": works}, authors=[author]))


def worker_loop(poll: float) -> None:
    from agora.worker import run_forever

    run_forever(poll_seconds=poll)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--engine-port", type=int, required=True)
    ap.add_argument("--web", required=True, help="the web app's address")
    args = ap.parse_args()
    s = get_settings()
    name = make_url(s.database_url).database or ""
    if s.env != "dev" or s.dev_auth or not name.startswith("launch_walk"):
        raise SystemExit("refusing to run: needs AGORA_ENV=dev, AGORA_DEV_AUTH off and a database named launch_walk*")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    from agora.main import create_app
    from agora.modules.security import keycloak

    idp, chat = SignIn(), Chat()
    feed, admin = Feed(f"http://localhost:{args.engine_port}"), SignInAdmin(idp)
    bridge.set_bridges(chat, feed)
    keycloak.set_admin(admin)
    papers()
    engines = FastAPI()
    engines.add_middleware(CORSMiddleware, allow_origins=[args.web], allow_methods=["*"], allow_headers=["*"])
    signin_routes(engines, idp, admin)
    engine_routes(engines, idp, feed)
    walk_routes(engines, idp, chat)
    app = create_app()
    side = uvicorn.Server(uvicorn.Config(engines, host="127.0.0.1", port=args.engine_port, log_level="warning"))
    threading.Thread(target=side.run, daemon=True).start()
    threading.Thread(target=worker_loop, args=(5.0,), daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="info")


if __name__ == "__main__":
    main()
