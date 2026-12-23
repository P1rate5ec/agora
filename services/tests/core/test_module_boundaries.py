"""Static check: a module never imports another module's `models` (CLAUDE.md: cross-module calls go through api.py).

A direct model import ties two modules' tables together and bypasses the owning module's rules, so new ones are
refused here. The allow-list below holds only what already existed on 2026-12-23, with the reason each is tolerated;
it is a shrinking list, never a growing one.
"""
from __future__ import annotations

import ast
import pathlib

MODULES = pathlib.Path(__file__).resolve().parents[2] / "agora" / "modules"

# "<module> -> <other>.models": why it is still allowed.
ALLOWED = {
    # The agent passport and the two agent kinds are one feature split over three packages: a passport must resolve an
    # agent of either kind (built-in `agents_agents`, bring-your-own `byoagent_agents`) and neither module offers a
    # resolve/scopes function. Tracked for a later api.py (see passport/README.md).
    "passport -> agents.models": "resolve agents of either kind, their approvals and audit rows",
    "passport -> byoagent.models": "resolve BYO agents and read their token scopes",
    # byoagent reads the shared approvals/audit tables of the built-in agents module (one approvals queue per owner).
    "byoagent -> agents.models": "one shared owner approvals queue and audit log",
    # Co-op model reads governance proposals to show which decisions a co-op took.
    "coopmodel -> governance.models": "reads governance proposals for the co-op's decision list",
}


def _cross_model_imports() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for path in sorted(MODULES.rglob("*.py")):
        module = path.relative_to(MODULES).parts[0]
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module, *(f"{node.module}.{a.name}" for a in node.names)]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            for name in names:
                parts = name.split(".")
                if len(parts) >= 4 and parts[:2] == ["agora", "modules"] and parts[3] == "models" and parts[2] != module:
                    key = f"{module} -> {parts[2]}.models"
                    found.setdefault(key, set()).add(f"{path.relative_to(MODULES)}:{node.lineno}")
    return found


def test_no_module_imports_another_modules_models():
    found = _cross_model_imports()
    new = {k: sorted(v) for k, v in found.items() if k not in ALLOWED}
    assert not new, ("these modules reach into another module's tables; add a function to that module's api.py "
                     f"instead: {new}")


def test_the_allow_list_has_no_stale_entries():
    """Once an entry is fixed it must leave the list, so the list can only shrink."""
    found = _cross_model_imports()
    assert sorted(set(ALLOWED) - set(found)) == []
