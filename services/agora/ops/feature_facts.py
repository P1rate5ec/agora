"""Facts about one module, read from its code and the registries (never from a list somebody has to keep up to date):
which other modules it uses, its switches, whether it asks the AI, its jobs, handlers, outbound work, notifications and
tables. Used by `agora.ops.feature`. What the code cannot tell is in the release manifest (core/release_schema.py)."""
from __future__ import annotations

import ast
import importlib.util
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from agora.core import events, release, sideeffects

_LAZY = re.compile(r"lazy|optional|_mod|_api|module")  # helpers like `lazy("vault")` that import another module


@lru_cache(maxsize=1)
def names() -> frozenset[str]:
    return frozenset(release.discover_modules())


@lru_cache(maxsize=128)
def _trees(module: str) -> tuple[ast.Module, ...]:
    spec = importlib.util.find_spec(f"agora.modules.{module}")
    if spec is None or not spec.submodule_search_locations:
        return ()
    root = Path(next(iter(spec.submodule_search_locations)))
    return tuple(ast.parse(p.read_text()) for p in sorted(root.rglob("*.py")))


@lru_cache(maxsize=128)
def _strings(module: str) -> frozenset[str]:
    """Every string constant except docstrings and other bare strings."""
    out: set[str] = set()
    for tree in _trees(module):
        bare = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
        out |= {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                and id(n) not in bare}
    return frozenset(out)


def _imported(node: ast.AST) -> set[str]:
    if isinstance(node, ast.Import):
        return {a.name for a in node.names}
    if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
        return {node.module, *(f"{node.module}.{a.name}" for a in node.names)}
    return set()


@lru_cache(maxsize=128)
def _imports(module: str) -> frozenset[str]:
    out: set[str] = set()
    for tree in _trees(module):
        for node in ast.walk(tree):
            out |= _imported(node)
            if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
                fn = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
                if _LAZY.search(fn) and node.args[0].value in names():
                    out.add(f"agora.modules.{node.args[0].value}")
    return frozenset(out | {s for s in _strings(module) if s.startswith("agora.modules.")})


def uses(module: str) -> set[str]:
    """Other modules whose code this one imports or loads. The ones it cannot run without are `requires`."""
    found = {i.split(".")[2] for i in _imports(module) if i.startswith("agora.modules.") and i.count(".") >= 2}
    return (found & names()) - {module}


def uses_ai(module: str) -> bool:
    return bool({"agora.core.llm", "agora.core.llm.get_llm", "agora.modules.agents.gateway"} & _imports(module))


def flags(module: str) -> set[str]:
    """The module's own switches (AGORA_FLAG_...)."""
    return {s for s in _strings(module) if re.fullmatch(r"AGORA_FLAG_[A-Z0-9_]+", s)}


def jobs(module: str) -> list[Any]:
    from agora.jobs import all_jobs

    return [j for j in all_jobs() if j.available and release.job_module(j) == module]


def handlers(module: str) -> list[str]:
    """Events the module reacts to, for every member, once it runs (those it hears anyway are left out)."""
    out = set()
    for etype, fns in events._handlers.items():
        for fn in fns:
            always = etype in release.ALWAYS_EVENTS or events.handler_name(fn) in release.ALWAYS_HANDLERS
            if release.module_of(fn) == module and not always:
                out.add(etype)
    return sorted(out)


def notification_kinds(module: str) -> list[str]:
    """Kinds of notification the module can send."""
    from agora.jobs import all_jobs
    from agora.modules.notifications import hidden

    other = set(events._handlers) | set(sideeffects.registered_kinds()) | {j.name for j in all_jobs()} | _published(module)
    return sorted(s for s in _strings(module)
                  if re.fullmatch(r"[a-z_]+(\.[a-z_]+)*", s) and s != module and s not in other
                  and ("." in s or s in hidden.KIND_ALIASES or s.startswith(tuple(hidden.PREFIX_ALIASES)))
                  and hidden.owner(s, names()) == module)


def _published(module: str) -> set[str]:
    out = set()
    for tree in _trees(module):
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) in ("publish", "emit"):
                out |= {a.value for a in n.args if isinstance(a, ast.Constant) and isinstance(a.value, str)}
    return out


def tables(module: str) -> list[Any]:
    from agora.core.db import Base

    mine = {m.local_table for m in Base.registry.mappers if release.module_of(m.class_) == module}
    return sorted(mine, key=lambda t: t.name)


def needed_by(module: str) -> list[str]:
    """Running modules that go off when this one does."""
    st = release.state()
    out = [module]
    for m in out:
        out += [n for n, r in st.modules.items() if m in r.requires and n not in out]
    return sorted(n for n in out[1:] if st.modules[n].running)
