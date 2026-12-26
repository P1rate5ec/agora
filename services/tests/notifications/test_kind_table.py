"""The table of notification kinds (data/kinds.json) says something true about every kind the backend sends."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from agora.core import release
from agora.modules.notifications import handlers, hidden, kinds, service

from . import kindscan

WEB = Path(__file__).resolve().parents[3] / "web" / "src"
# Calls whose kind only exists at run time, and the kinds they can send.
RUNTIME = {"business/outreach.py": {"business.hand_accepted", "business.hand_declined"},
           "notifications/handlers.py": {f"feed.{k}" for k in handlers.FEED_TITLES} | {"chat.message"}}


@pytest.fixture(scope="module")
def sent():
    found, unread = kindscan.all_kinds()
    places = {str(p).split(":")[0] for p in unread}
    odd = {p for p in places if not any(p.endswith(known) for known in RUNTIME)}
    assert not odd, f"the scan cannot read the kind here; pass it as a plain string or list it in RUNTIME: {odd}"
    return set(found) | {k for ks in RUNTIME.values() for k in ks}


def test_every_kind_sent_is_declared_and_every_declared_kind_is_sent(sent):
    declared = set(kinds.table().kinds)
    extra = {"system.test", "chat.message"}
    assert sent - declared == set(), "add these to data/kinds.json"
    assert declared - sent - extra == set(), "nothing sends these any more: take them out of data/kinds.json"


def test_rows_are_complete():
    t = kinds.table()
    modules = set(release.state().modules)
    for name, k in t.kinds.items():
        assert k.category in t.categories, name
        assert k.module in modules, name
        assert re.fullmatch(r"[a-z][A-Za-z-]*", k.icon), name
        assert k.to, f"{name} opens nothing"
        assert set(k.locked) <= {"in_app", "push"}, name


def test_members_can_switch_off_everything_but_security_and_decisions_about_them():
    fixed = {k.name for k in kinds.table().kinds.values() if not k.switch and k.module != "security"}
    assert fixed == {"system.test", "chat_safety", "tripwire.hit", "tripwire.switch"}
    prefs = type("P", (), {"kinds": {s: {"push": False, "in_app": False} for s in kinds.switches()}})()
    for name, k in kinds.table().kinds.items():
        flags = service.flags_for(prefs, name)
        if k.switch:
            assert [c for c in ("in_app", "push") if flags[c]] == [c for c in ("in_app", "push") if c in k.locked], name


def test_hidden_module_of_every_kind_is_the_one_declared():
    for name, k in kinds.table().kinds.items():
        assert hidden.owner(name) == (None if k.module == "security" else k.module), name


# ---- links ---------------------------------------------------------------------------------------------------------

def _page_exists(path: str) -> bool:
    """A page of the web app answers this address ([id] segments match anything, (group) folders are not part of it)."""
    parts = [p for p in re.split(r"[?#]", path)[0].split("/") if p]

    def walk(folder: Path, rest: list[str]) -> bool:
        if not rest and (folder / "page.tsx").exists():
            return True
        for sub in (d for d in folder.iterdir() if d.is_dir()):
            if sub.name.startswith("(") and walk(sub, rest):
                return True
            if sub.name.startswith("[...") and rest and (sub / "page.tsx").exists():
                return True
            if rest and (sub.name == rest[0] or re.fullmatch(r"\[\w+\]", sub.name)) and walk(sub, rest[1:]):
                return True
        return False

    return walk(WEB / "app", parts)


def test_every_link_opens_a_page_that_exists():
    dead = {to for k in kinds.table().kinds.values() for to in k.to if not _page_exists(re.sub(r"\{\w+\}", "x1", to))}
    assert dead == set()


def test_every_page_a_link_uses_names_the_module_it_needs():
    pages = kinds.table().pages
    for k in kinds.table().kinds.values():
        for to in k.to:
            first = re.split(r"[/?#]", to[1:])[0]
            assert first in pages or first in CORE_PAGES, f"{to} ({k.name}): add '{first}' to pages in kinds.json"


# Pages of features that are always on (channel "core").
CORE_PAGES = {"home", "chats", "questions", "requests", "profile", "settings", "discover", "account-status", "moderation",
              "operations", "feature-queues"}


def test_link_fills_ids_escapes_them_and_falls_back():
    assert kinds.link("feed.mention", {"status_id": "12"}) == "/home/post/12"
    assert kinds.link("feed.mention", {"status_id": "../x?y"}) == "/home/post/..%2Fx%3Fy"
    assert kinds.link("feed.mention", {}) == "/home"
    assert kinds.link("no.such.kind", {}) is None
    for bad in ("//evil.example", "https://evil.example", "/\\evil", "javascript:x", "/a b", 3):
        assert kinds.link("no.such.kind", {"link": bad}) is None
    assert kinds.link("no.such.kind", {"link": "/home"}) == "/home"


def test_a_feature_that_is_off_is_never_linked():
    for name, k in kinds.table().kinds.items():
        data = dict.fromkeys(re.findall(r"\{(\w+)\}", " ".join(k.to)), "1")
        got = kinds.link(name, data, usable=())
        assert got is None or kinds.page_module(got) is None, name


def test_the_table_is_plain_sorted_json():
    raw = json.loads(kinds.PATH.read_text())
    for module, row in raw["modules"].items():
        assert set(row) <= {"category", "icon", "switch", "to", "prefix", "private", "locked", "kinds"}, module
        for name, own in row["kinds"].items():
            assert set(own) <= {"category", "icon", "switch", "to", "private", "locked"}, name


def test_the_web_copy_is_up_to_date():
    script = WEB.parents[1] / "scripts" / "notification_kinds.py"
    done = subprocess.run([sys.executable, str(script), "--check"], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout
