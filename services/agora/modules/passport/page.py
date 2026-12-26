"""The passport as a web page anyone can open, without an account. Every value is escaped; no script, no outside file."""
from __future__ import annotations

import base64
import hashlib
from datetime import datetime
from html import escape
from typing import Any

from fastapi.responses import HTMLResponse

CSS = ("body{font:16px/1.5 system-ui,sans-serif;max-width:40rem;margin:0 auto;padding:1.5rem 1rem;color:#1a1a1a;background:#fff}"
       "h1{font-size:1.5rem;overflow-wrap:anywhere}h2{font-size:1.1rem;margin-top:1.5rem}dt{font-weight:600}dd{margin:0 0 .5rem}"
       "li,dd{overflow-wrap:anywhere}.s{border:2px solid;border-radius:.5rem;padding:.5rem .75rem}.stop{color:#8c1c13}"
       "@media(prefers-color-scheme:dark){body{color:#eee;background:#161616}a{color:#9cc4ff}.stop{color:#ff9d94}}")
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; style-src 'sha256-"
                               + base64.b64encode(hashlib.sha256(CSS.encode()).digest()).decode() + "'",
    "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow",
}
SCOPES = {  # byoagent's scopes, said about the agent; one that is missing here is shown by its own name
    "people.search": "search public profiles for its owner", "groups.read": "read the groups its owner chose",
    "groups.post": "post in the groups its owner chose, marked as AI", "profile.read": "read what its owner chose to share with AI",
    "connect.draft": "draft connect requests; only its owner can send them", "terms.read": "read published terms",
    "a2a.handshake": "compare notes with other members' agents about a possible match",
    "notifications.read": "read its owner's notifications", "connections.read": "see who its owner is connected with",
    "approvals.read": "see what is waiting for its owner's approval", "drafts.write": "draft group posts for its owner to approve",
    "search.read": "search public groups, posts and papers for its owner",
    "questions.read": "read the question forum, from people who share with AI",
    "requests.read": "see its owner's open connect requests and who they are with",
    "search.read": "search public groups, posts and papers for its owner",
    "questions.read": "read forum questions and answers of people who share with AI",
    "requests.read": "see its owner's open connect requests",
}


def scope_text(scope: str) -> str:
    return SCOPES.get(scope, scope)


def _when(iso: str | None) -> str:
    return datetime.fromisoformat(iso).strftime("%d %b %Y, %H:%M UTC") if iso else "unknown"


def _tests(title: str, tests: list[dict[str, Any]]) -> str:
    if not tests:
        return ""
    rows = "".join(f"<li>{escape(t['name'])}: {escape(t['result'])}"
                   f"{' (agent version ' + escape(t['agent_version']) + ')' if t['agent_version'] else ''}, {_when(t['at'])}</li>" for t in tests)
    return f"<h2>{title}</h2><ul>{rows}</ul>"


def render(doc: dict[str, Any]) -> HTMLResponse:
    tr, may = doc["track_record"], doc["permissions"]
    active = doc["status"] == "active"
    status = "This agent is working." if active else "This agent has been stopped. It can no longer do anything on Agora."
    can = "".join(f"<li>{escape(scope_text(s))}</li>" for s in may["scopes"]) or "<li>nothing right now</li>"
    tests = _tests("Tests passed", doc["tests_passed"]) + _tests("Tests failed", doc["tests_failed"]) or "<h2>Tests</h2><p>None recorded.</p>"
    trial = "<p class=\"s stop\">Test server: this passport is signed with a throw-away key and proves nothing.</p>" \
        if doc.get("signature", {}).get("ephemeral") else ""
    body = (
        f"<h1>{escape(doc['name'])} <small>(AI agent)</small></h1>{trial}<p class=\"s{'' if active else ' stop'}\">{status}</p>"
        f"<dl><dt>Answers to</dt><dd>{escape(doc['owner']['name'])}{' (pen name)' if doc['owner']['kind'] == 'pen_name' else ''}</dd>"
        f"<dt>This page was made</dt><dd>{_when(doc['issued_at'])}</dd></dl>"
        f"<h2>What it may do</h2><ul>{can}</ul><p>Groups it may post in: {int(may['groups_may_post_count'])}</p>"
        f"<h2>What it can never do</h2><ul>{''.join(f'<li>{escape(n)}</li>' for n in may['never'])}</ul>{tests}"
        f"<h2>Record on Agora</h2><ul><li>Actions: {int(tr['actions'])}</li><li>Requests its owner approved: {int(tr['approvals_granted'])}</li>"
        f"<li>Requests its owner refused: {int(tr['approvals_refused'])}</li><li>Reports upheld against it: {int(tr['reports_upheld'])}</li></ul>"
        f"<p>{escape(doc['notice'])}</p><p>Only trust this page at Agora's own address. "
        f"<a href=\"/v1/passport/{escape(doc['agent_id'])}\">The signed version, for software</a></p>")
    return HTMLResponse("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width\">"
                        f"<title>Agent passport</title><style>{CSS}</style></head><body><main>{body}</main></body></html>", headers=HEADERS)
