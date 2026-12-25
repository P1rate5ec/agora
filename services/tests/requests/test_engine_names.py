"""Members never see the names of the engines behind chat, the feed, video or sign-in. This scans the strings of
every module that is switched on; operator-only text (log lines, internal errors) is skipped or listed below."""
import ast
import json
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2] / "agora"
NAMES = re.compile(r"\b(Zulip|Mastodon|Jitsi|Keycloak)\b")
INTERNAL_CALLS = {"RuntimeError", "BridgeError", "debug", "info", "warning", "error", "exception", "critical"}
# Text only operators read.
OPERATOR_TEXT = ("deleted in Keycloak first", " in Keycloak and review their recent activity")


def live_modules() -> list[Path]:
    manifest = json.loads((PACKAGE / "release_manifest.json").read_text())["modules"]
    return [PACKAGE / "modules" / name for name, m in manifest.items() if m["channel"] != "off"]


def member_strings(source: str) -> list[str]:
    tree = ast.parse(source)
    skip: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            skip.add(id(node.value))  # docstrings
        if isinstance(node, ast.Call):
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if name in INTERNAL_CALLS:
                skip.update(id(n) for n in ast.walk(node))
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and id(n) not in skip]


def test_no_engine_names_in_member_facing_strings():
    found = [(str(path.relative_to(PACKAGE)), text) for module in live_modules() for path in sorted(module.rglob("*.py"))
             for text in member_strings(path.read_text()) if NAMES.search(text) and text not in OPERATOR_TEXT and not text.endswith(OPERATOR_TEXT)]
    assert found == []


def test_the_scan_sees_a_chat_message():
    assert member_strings('def f(x):\n    post(f"Video call (Jitsi): {x}")') == ["Video call (Jitsi): "]


def test_intro_and_interview_messages_say_video_call(client, db, make_user, chat):
    from agora.core import groups
    from tests.conftest import auth

    a, b, c = make_user("A"), make_user("B"), make_user("C")
    rid = client.post("/v1/requests", json={"to_user_id": b.id}, headers=auth(a)).json()["id"]
    assert client.post(f"/v1/requests/{rid}/accept", headers=auth(b)).status_code == 200
    g = groups.create_group(db, "Lab", a.id, [])
    db.commit()
    body = {"group_id": g.id, "newcomer_id": c.id}
    assert client.post("/v1/requests/group-interviews", json=body, headers=auth(a)).status_code == 201
    sent = str(chat.calls)
    assert sent.count("Video call: ") == 2 and not NAMES.search(sent)


def test_no_call_link_without_a_video_service(client, db, make_user, chat, monkeypatch):
    from agora.core import groups
    from tests.conftest import auth

    monkeypatch.setenv("AGORA_VIDEO_CALLS", "0")
    a, b, c = make_user("A"), make_user("B"), make_user("C")
    rid = client.post("/v1/requests", json={"to_user_id": b.id}, headers=auth(a)).json()["id"]
    iv = client.post(f"/v1/requests/{rid}/accept", headers=auth(b)).json()["interview"]
    assert iv["jitsi_url"] is None
    g = groups.create_group(db, "Lab", a.id, [])
    db.commit()
    body = {"group_id": g.id, "newcomer_id": c.id}
    assert client.post("/v1/requests/group-interviews", json=body, headers=auth(a)).json()["jitsi_url"] is None
    assert all(i["jitsi_url"] is None for i in client.get("/v1/requests/interviews", headers=auth(a)).json())
    assert "Video call" not in str(chat.calls) and "/meet/" not in str(chat.calls)
    assert client.get(f"/v1/meet/interview/{iv['id']}", headers=auth(a)).status_code == 404
