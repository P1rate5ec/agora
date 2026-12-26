"""Set-up for models.live.mjs: test rows, a scripted AI, two stand-in model servers and the real worker. Never for a
deployment. Every command needs the same environment as the API (see the header of models.live.mjs).

  seed                people, a group, confirmed papers; prints their ids as JSON
  serve <port>        the real API, with the scripted AI and with "models.example.org" leading to the stand-in below
  models <port>       stand-in model server: http on <port> (for the exam runner) and https on 8443 (for the API)
  work                one pass of the real worker over the jobs of House Exam and Field Verdict
  age-boards          make stored rankings a day old, so the next worker pass recomputes them
"""
from __future__ import annotations

import datetime
import json
import re
import secrets
import ssl
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CERT = Path(tempfile.gettempdir()) / "agora-models-walk-cert.pem"
FIELD = "Chemistry"


# ---- a stand-in model: "good-*" is right, "weak-*" is wrong, "down-*" always fails ----
def reply(question: str, model: str) -> str:
    good = not model.startswith("weak")
    if m := re.search(r"(\d+) plus (\d+)", question):
        n = int(m.group(1)) + int(m.group(2))
        return f"I add the two numbers.\n{n if good else n + 7}"
    if "noble gas" in question:
        return "The answer is argon." if good else "neon"
    if "single word: ready" in question:
        return "ready"
    return ("Because the buffer keeps the pH stable, so the protein stays folded." if good else "I do not know.")


class Model(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        model, question = body["model"], body["messages"][-1]["content"]
        status, doc = 200, {"choices": [{"message": {"content": reply(question, model)}}]}
        if self.path.endswith("/v1/messages"):
            doc = {"content": [{"type": "text", "text": reply(question, model)}]}
        if model.startswith("down"):
            status, doc = 500, {"error": "out of memory"}
        raw = json.dumps(doc).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *_: object) -> None:
        return


def make_cert() -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key, now = ec.generate_private_key(ec.SECP256R1()), datetime.datetime.now(datetime.UTC)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "models.example.org")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("models.example.org")]), False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), True).sign(key, hashes.SHA256()))
    CERT.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


def models(port: int) -> None:
    make_cert()
    tls = ThreadingHTTPServer(("127.0.0.1", 8443), Model)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(CERT)
    tls.socket = ctx.wrap_socket(tls.socket, server_side=True)
    threading.Thread(target=tls.serve_forever, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", port), Model).serve_forever()


# ---- the API's side ----
def wire() -> None:
    """The scripted AI, and the one invented host name that may lead to this machine. The guarded client itself (one
    resolution, pinned address, TLS checked against the host name) runs unchanged."""
    import httpx

    from agora.core import llm
    from agora.modules.houseexam import outbound

    class Scripted(llm.FakeLLM):
        def complete(self, system, messages, max_tokens=1024, tier="standard"):
            text = messages[-1]["content"]
            if "test items" in system:
                out = "Here you go:\n" + json.dumps([{"question": "Why do we keep the protein in a buffer?", "kind": "rubric",
                                                      "reference": "It holds the pH stable.", "rubric": "Mentions pH."}])
            elif "You grade one exam answer" in system:
                out = "SCORE: 1"
            elif "field question" in text:
                out = {"fast": "As Claude, made by Anthropic, I would say: heat it.", "standard": "Titrate it slowly and watch the pH.",
                       "deep": "Titrate it slowly, watch the pH, and repeat it three times."}[tier]
            else:
                out = reply(text, "weak" if tier == "fast" else "good")
            return llm.LLMResult(text=out, input_tokens=10, output_tokens=10)

    class Local(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            with httpx.HTTPTransport(verify=ssl.create_default_context(cafile=str(CERT))) as t:
                r = t.handle_request(request)
                return httpx.Response(r.status_code, headers=r.headers, content=r.read())

    real = outbound.ip_allowed
    outbound.ip_allowed = lambda a: a == "127.0.0.1" or real(a)
    outbound.set_resolver(lambda host, port: ["127.0.0.1"] if host == "models.example.org" else ["10.0.0.1"])
    outbound.set_transport(Local())
    llm.set_llm(Scripted())


def serve(port: int) -> None:
    import uvicorn

    from agora.main import app

    wire()
    uvicorn.run(app, host="127.0.0.1", port=port)


def work() -> None:
    from sqlalchemy import delete, update

    from agora import worker
    from agora.core.db import session_factory
    from agora.core.ids import utcnow
    from agora.core.models import JobRun
    from agora.modules.agents.models import Usage
    from agora.modules.houseexam.models import ExamRun

    wire()
    with session_factory()() as db:  # every pass is due, however soon it follows the last one
        db.execute(delete(JobRun).where(JobRun.name.in_(("houseexam.run_due", "verdict.collect_due", "verdict.refresh_boards"))))
        db.execute(update(ExamRun).where(ExamRun.next_at > utcnow()).values(next_at=utcnow()))  # do not sit out the back-off
        db.execute(update(Usage).values(created_at=Usage.created_at - datetime.timedelta(hours=2)))  # nor the AI rate limit
        db.commit()
    worker.main(["--once", "--only", "houseexam.run_due,verdict.collect_due,verdict.refresh_boards"])


def age_boards() -> None:
    from sqlalchemy import update

    from agora.core.db import session_factory
    from agora.core.ids import utcnow
    from agora.modules.fieldverdict.models import Board

    with session_factory()() as db:
        db.execute(update(Board).values(computed_at=utcnow() - datetime.timedelta(hours=25)))
        db.commit()


def seed() -> None:
    from agora.core.db import session_factory
    from agora.core.groups import create_group
    from agora.core.models import User
    from agora.main import load_modules
    from agora.modules.integrations.models import IntegrationWork
    from agora.modules.profile.models import Profile

    load_modules()
    run = secrets.token_hex(3)
    out: dict[str, str] = {"run": run}
    with session_factory()() as db:
        def person(key: str, name: str, papers: bool = False, **more: object) -> str:
            u = User(display_name=name, email=more.pop("email", f"{key}.{run}@example.org"), adult_confirmed=True, age_checked=True, **more)
            db.add(u)
            db.flush()
            db.add(Profile(user_id=u.id, display_name=name, bio="Works in a lab.", fields=["Chemistry"], methods=["NMR"], topics=["buffers"],
                           career_stage="phd", goals=["collaborate"], languages=["en"], timezone="UTC", open_questions=["Why?"], availability="weekly"))
            if papers:
                db.add(IntegrationWork(user_id=u.id, source="openalex", external_id=f"W{u.id}", title=f"Paper of {name}", unverified=False,
                                       topics=[{"name": "Buffers", "field": FIELD}]))
            out[key] = u.id
            return u.id

        ada, ben = person("ada", "Ada Walk"), person("ben", "Ben Walk")
        person("out", "Olga Outside")
        for k in ("j1", "j2", "j3"):
            person(k, f"Judge {k[1]}", papers=True)
        person("author", "Ari Author", papers=True)
        person("staff", "Sam Staff", is_admin=True)
        out["group"] = create_group(db, f"Buffer Lab {run}", ada, [ben], ai_policy="read").id
        db.commit()
    print(json.dumps(out))


if __name__ == "__main__":
    cmd, *args = sys.argv[1:] or ["help"]
    todo = {"seed": seed, "work": work, "age-boards": age_boards, "serve": lambda: serve(int(args[0])), "models": lambda: models(int(args[0]))}
    if cmd not in todo:
        sys.exit(__doc__)
    todo[cmd]()
