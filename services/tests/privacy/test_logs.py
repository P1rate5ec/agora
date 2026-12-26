"""Logs carry no member id, e-mail address or text: what modules log is scanned in the source, and what the running
app logs while a member writes, is refused and is deleted is scanned as it comes out."""
from __future__ import annotations

import ast
import logging
import re
from pathlib import Path

from agora.core import sideeffects
from agora.modules.account import service
from tests.conftest import auth

AGORA = Path(__file__).resolve().parents[2] / "agora"
METHODS = {"debug", "info", "warning", "error", "critical", "exception"}
# What a member wrote or who they are. Ids of things (a deal, a study, a run) are redacted by core.http on the way out.
PERSONAL = re.compile(r"(?:^|\.|_)(?:user_id|uid|owner_id|email|e_mail|display_name|full_name|body|text|note|question|prompt"
                      r"|message_text|content|title|payload)$")


def _name(node: ast.expr) -> str:
    if isinstance(node, ast.Attribute):
        return f"{_name(node.value)}.{node.attr}"
    return node.id if isinstance(node, ast.Name) else ""


def test_no_log_call_is_given_a_member_or_their_words():
    bad = []
    for path in sorted(AGORA.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in METHODS
                    and _name(node.func.value).split(".")[-1] in ("log", "logger", "logging")):
                continue
            values = [*node.args[1:], *(v.value for a in node.args[:1] if isinstance(a, ast.JoinedStr)
                                        for v in a.values if isinstance(v, ast.FormattedValue))]
            bad += [f"{path.relative_to(AGORA)}:{node.lineno} {_name(v)}" for v in values
                    if PERSONAL.search(_name(v)) or _name(v).endswith(("user.id", "u.id", "member.id"))]
    assert not bad, "a log line may say what failed, never for whom or with which words:\n" + "\n".join(bad)


def test_the_running_app_logs_no_member_and_no_words(client, db, make_user, chat, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    me = make_user("Quenby Zephyrine Ott", email="quenby.ott@example.org", zulip_user_id=None)

    def down(*_a, **_k):
        raise RuntimeError("engine said no to quenby.ott@example.org")

    monkeypatch.setattr(chat, "create_user", down)
    service.provision_user(db, me.id)
    db.commit()
    client.post("/v1/support/tickets", json={"subject": "zqmine", "body": "zqmine secret", "category": "bug"}, headers=auth(me))
    client.post("/v1/questions", json={"title": "zqmine"}, headers=auth(me))  # refused: too short or incomplete
    client.get("/v1/search", params={"q": "zqmine", "type": "people"}, headers=auth(me))
    client.request("DELETE", "/v1/account/me", params={"now": True}, headers=auth(me))
    sideeffects.drain(db)
    said = "\n".join(r.getMessage() + (r.exc_text or "") for r in caplog.records if r.name.split(".")[0] in ("agora", "uvicorn"))
    for word in (me.id, "quenby", "Quenby", "zqmine"):
        assert word not in said, [ln for ln in said.splitlines() if word in ln][:5]
