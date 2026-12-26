"""Words members read from the server: refusals, notifications and e-mails. They never name the software Agora is built
from, promise something that does not exist yet, or claim what nobody can prove. (Refusals that only a program can
trigger may name a field; the apps show a plain sentence instead: web/src/lib/api/http.ts.)"""
from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "agora"
ENGINES = re.compile(r"\b(zulip|mastodon|keycloak|jitsi|postgres(ql)?|redis|fastapi|uvicorn|sidekiq|meilisearch|pgvector|celery)\b", re.IGNORECASE)
PROMISES = re.compile(r"\b(coming soon|not (?:yet )?implemented|todo|tbd|lorem ipsum|stay tuned|work in progress)\b", re.IGNORECASE)
CLAIMS = re.compile(r"\b(100 ?% (?:secure|safe|private|anonymous)|completely (?:secure|safe|anonymous)|unhackable|unbreakable|military[- ]grade|bank[- ]grade"
                    r"|guaranteed? (?:safe|secure|private|match)|impossible to (?:hack|trace|leak)|perfect match|nobody can ever)\b", re.IGNORECASE)
BLAME = re.compile(r"\b(you failed|your fault|illegal (?:value|input)|you did it wrong|stupid|invalid user)\b", re.IGNORECASE)
RAW = re.compile(r"\b[a-z]+[a-z0-9]*(_[a-z0-9]+)+\b|\bpayload\b|\bJSON\b|\bUUID\b|\bNone\b|\bnull\b|\benum\b")
REFUSALS = {"BadRequest", "Conflict", "Forbidden", "NotFound", "HTTPException"}
NOTICES = {"notify", "_notify", "tell", "_tell", "_tell_owner"}
STAFF_ONLY = ("ops/", "modules/staffaudit/", "modules/bridge/", "modules/payments/inbox.py")


def _text(node: ast.AST | None) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "…" for v in node.values)
    if isinstance(node, ast.BinOp):
        return _text(node.left) + _text(node.right)
    if isinstance(node, ast.IfExp):
        return f"{_text(node.body)} | {_text(node.orelse)}"
    return ""


def _said(names: set[str]) -> Iterator[tuple[str, str]]:
    for path in sorted(ROOT.rglob("*.py")):
        where = path.relative_to(ROOT).as_posix()
        if where.startswith(STAFF_ONLY):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) in names:
                for arg in [*node.args, *(k.value for k in node.keywords if k.arg in ("detail", "title", "body"))]:
                    if (text := _text(arg)) and re.search(r"\w \w", text):
                        yield f"{where}:{node.lineno}", text


def _hits(names: set[str], *rules: re.Pattern[str]) -> list[str]:
    return [f"{at}: {text}" for at, text in _said(names) if any(r.search(text) for r in rules)]


def test_the_scan_sees_the_texts():
    assert len(list(_said(REFUSALS))) > 1000 and len(list(_said(NOTICES))) > 250


def test_no_engine_names_promises_claims_or_blame():
    assert _hits(REFUSALS | NOTICES, ENGINES, PROMISES, CLAIMS, BLAME) == []


def test_notifications_have_no_field_names_or_raw_values():
    assert _hits(NOTICES, RAW) == []


def test_filter_reasons_are_never_shown_raw():
    raw = re.compile(r"not allowed: \"\s*\+\s*\", \"\.join|not allowed: \{', '\.join")
    assert [p.name for p in (ROOT / "modules").rglob("*.py") if raw.search(p.read_text(encoding="utf-8"))] == []
