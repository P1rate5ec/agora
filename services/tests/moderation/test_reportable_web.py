"""The web app's list of reportable things (its own test checks that each can be reported from a screen) is this one.

Update it with: UPDATE_FIXTURES=1 pytest tests/moderation/test_reportable_web.py"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from agora.modules.moderation import content

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "web/src/lib/__tests__/fixtures/reportable.json"


def test_the_web_list_is_current():
    now = {ref: {"label": s.label, **({"within": s.within[0]} if s.within else {})} for ref, s in sorted(content.surfaces().items())}
    if os.environ.get("UPDATE_FIXTURES"):
        FIXTURE.write_text(json.dumps(now, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == now, "run it with UPDATE_FIXTURES=1 and place a ReportContent"


def test_a_screen_sends_the_id_the_server_looks_up():
    """`by` is the column a report's id is looked up in. A screen that has only a member's or a group's id for something
    (a profile, an AI room) needs a surface that is looked up by it; every other one is reported by its own id."""
    seen = 0
    for path in (ROOT / "web/src").rglob("*.tsx"):
        if "__tests__" in path.parts:
            continue
        for ref, agent, given in re.findall(r"""surface[=:] ?"([a-z]+:[a-z_]+)",?( agent)? id[=:] ?\{?([^,}\s]+)""", path.read_text(encoding="utf-8")):
            s, seen = content.surfaces()[ref], seen + 1
            name = re.sub(r"([A-Z])", lambda m: "_" + m.group().lower(), re.split(r"[.?]+", given)[-1])  # userId -> user_id
            own = {"id", f"{s.key}_id"}
            assert name in (own if s.by == "id" else {s.by}), f"{path.name} reports {ref} by {given}; the server looks it up by {s.by}"
    assert seen > 80


def test_every_features_own_report_reaches_something_staff_can_open():
    """A module that files a report itself names a surface (or an alias of one), so staff can read it and take it down."""
    known = {*content.surfaces(), *(a for s in content.surfaces().values() for a in s.aliases), "outsideear_report"}
    known |= {ref.split(":")[0] for ref in known}  # "coldread:{kind}:{id}": the key is filled in when it runs
    for path in (ROOT / "services/agora/modules").rglob("*.py"):
        if path.parent.name == "moderation":
            continue
        source = path.read_text(encoding="utf-8")
        for call in re.finditer(r"\.(?:system_)?report\(\s*db,[^\n]*?\"other\",\s*(f\"[^\"]+\"|\w+)", source):
            named = call.group(1)
            if named.startswith('f"') and " " in named:
                continue  # here "other" is the reason and this is the note: the report is about an account
            if named.startswith('f"'):
                refs = [named[2:-1]]
            else:  # a variable: every value it is given in this file
                refs = re.findall(rf"\b{named}\s*=\s*(?:\(?\s*)f\"([^\"]+)\"", source) or re.findall(r"f\"([a-z_]+:[^\" ]*\{[^\" ]+)\"", source)
                refs = [r for r in refs if r.startswith(path.parent.name)]
            assert refs, f"{path.name}: {call.group(0)}"
            for ref in refs:
                head = ref.split(":{")[0].split("{")[0].rstrip(":")
                assert head in known, f"{path.parent.name}/{path.name} reports {ref}: no surface has that name"
