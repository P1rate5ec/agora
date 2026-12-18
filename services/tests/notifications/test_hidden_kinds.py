"""Kinds of switched-off modules are hidden whatever their shape: the bare module name, `<module>.<x>`, and the
kinds named after another module (aliases). Every kind literal in the source has an owning module."""
from __future__ import annotations

import pathlib
import re

import pytest

from agora.modules.notifications import hidden, service
from agora.modules.notifications.models import NotificationItem

ROOT = pathlib.Path(__file__).resolve().parents[2] / "agora"
MODULES = {p.name for p in (ROOT / "modules").iterdir() if p.is_dir() and (p / "__init__.py").exists()}
# notify(db, user, "<kind>", ...), deliver(...), and modules' own _notify(db, user, "<kind>", ...) wrappers
CALL = re.compile(r"\b(?:_?notify|deliver)\(\s*[^,()]+,\s*[^,()]+,\s*f?([\"'])([^\"'{]*)")
KIND = re.compile(r"^[a-z][a-z0-9_.]*$")  # a kind, not a title (some wrappers take the title third)


def _source_kinds() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for f in ROOT.rglob("*.py"):
        for m in CALL.finditer(f.read_text()):
            if KIND.match(m.group(2)):
                found.setdefault(m.group(2), set()).add(str(f.relative_to(ROOT)))
    return found


def test_every_kind_literal_in_the_source_has_an_owning_module():
    kinds = _source_kinds()
    assert len(kinds) > 50, "the scan found too few kinds: the pattern no longer matches the call sites"
    orphans = {k: sorted(v) for k, v in kinds.items()
               if not k.startswith(hidden.NEVER_HIDDEN_PREFIX) and hidden.owner(k, MODULES) not in MODULES}
    assert not orphans, f"add these kinds to notifications/hidden.py KIND_ALIASES or PREFIX_ALIASES: {orphans}"


def test_aliases_name_real_modules():
    assert set(hidden.KIND_ALIASES.values()) | set(hidden.PREFIX_ALIASES.values()) <= MODULES


def test_owner_rule():
    assert hidden.owner("ifwevanish", MODULES) == "ifwevanish"
    assert hidden.owner("blindvalidation", MODULES) == "blindvalidation"
    assert hidden.owner("vault.recovery", MODULES) == "vault"
    assert hidden.owner("group.ai_policy", MODULES) == "agents"
    assert hidden.owner("escrow_funded", MODULES) == "escrow"
    assert hidden.owner("ifwevanishing", MODULES) is None  # a longer word is not the module
    assert hidden.owner("security.new_sign_in", MODULES) is None


@pytest.mark.parametrize("module,kinds", [
    ("ifwevanish", ["ifwevanish", "ifwevanish.released"]),
    ("blindvalidation", ["blindvalidation"]),
    ("agents", ["group.ai_policy"]),
    ("escrow", ["escrow_funded"]),
])
def test_kinds_of_an_off_module_are_not_stored_listed_or_counted(db, make_user, monkeypatch, module, kinds):
    u = make_user("Ann")
    for k in [*kinds, "questions.answered", "security.new_sign_in"]:
        db.add(NotificationItem(user_id=u.id, kind=k, title=k, body=""))
    db.commit()
    monkeypatch.setenv(f"AGORA_FEATURE_{module.upper()}", "off")
    listed = sorted(i.kind for i in service.list_items(db, u.id))
    assert listed == ["questions.answered", "security.new_sign_in"]
    assert service.unread_count(db, u.id) == 2
    for k in kinds:
        assert hidden.kind_hidden(k)
        assert service.deliver(db, u.id, k, "t") is None
    assert not hidden.kind_hidden("questions.answered")
    monkeypatch.delenv(f"AGORA_FEATURE_{module.upper()}")
    assert service.unread_count(db, u.id) == 2 + len(kinds)  # nothing was deleted


def test_security_notices_are_never_hidden(db, make_user, monkeypatch):
    u = make_user("Ann")
    db.add(NotificationItem(user_id=u.id, kind="security.new_sign_in", title="t", body=""))
    db.commit()
    monkeypatch.setenv("AGORA_FEATURE_SECURITY", "off")
    monkeypatch.setenv("AGORA_FEATURE_VAULT", "off")
    assert not hidden.kind_hidden("security.new_sign_in")
    assert not hidden.kind_hidden("security.vault_recovery_approved")
    assert [i.kind for i in service.list_items(db, u.id)] == ["security.new_sign_in"]
