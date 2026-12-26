"""Reads every notification kind the backend can send straight from the source (no test has to trigger it).

A kind is the third argument of `notify(db, user, kind, ...)` (agora/core/notify.py) or of `service.deliver`. It is
followed through module wrappers (`tell(db, user, kind, ...)` that call notify), f-strings, module constants, local
variables and conditionals. What cannot be followed is returned as unresolved: the test then fails, so a new way of
building a kind has to be made readable (or listed) instead of slipping past the declared table."""
from __future__ import annotations

import ast
import itertools
import pathlib
from collections import defaultdict
from dataclasses import dataclass, field

ROOT = pathlib.Path(__file__).resolve().parents[2] / "agora"
MAX_DEPTH = 8
Func = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass
class Package:
    """The source of one module: its functions by name, its constants and every call with the function it is in."""

    name: str
    funcs: dict[str, list[Func]] = field(default_factory=lambda: defaultdict(list))
    consts: dict[str, list[ast.expr]] = field(default_factory=lambda: defaultdict(list))
    calls: list[tuple[str, int, Func | None, ast.Call]] = field(default_factory=list)
    file_of: dict[int, str] = field(default_factory=dict)  # id(function) -> file
    senders: dict[str, set[str]] = field(default_factory=dict)  # file -> names core's notify() has in it


def _called(call: ast.Call) -> str:
    f = call.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def load(folder: pathlib.Path) -> Package:
    pkg = Package(folder.name)
    for path in sorted(folder.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign):
                _assign(pkg.consts, node)
        file = str(path.relative_to(folder))
        pkg.senders[file] = {a.asname or a.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                             and node.module == "agora.core.notify" for a in node.names}
        _walk(pkg, file, tree, None)
    return pkg


def _assign(into: dict[str, list[ast.expr]], node: ast.Assign) -> None:
    for target in node.targets:
        if isinstance(target, ast.Name):
            into[target.id].append(node.value)
        elif isinstance(target, ast.Tuple):
            values = _tuples(node.value, len(target.elts))
            for i, t in enumerate(target.elts):
                if isinstance(t, ast.Name):
                    into[t.id] += [v.elts[i] for v in values]


def _tuples(value: ast.expr, size: int) -> list[ast.Tuple]:
    if isinstance(value, ast.IfExp):
        return _tuples(value.body, size) + _tuples(value.orelse, size)
    return [value] if isinstance(value, ast.Tuple) and len(value.elts) == size else []


def _walk(pkg: Package, file: str, node: ast.AST, inside: Func | None) -> None:
    for child in ast.iter_child_nodes(node):
        here = inside
        if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
            pkg.funcs[child.name].append(child)
            pkg.file_of[id(child)] = file
            here = child
        if isinstance(child, ast.Call):
            pkg.calls.append((file, child.lineno, inside, child))
        _walk(pkg, file, child, here)


def _params(fn: Func) -> list[ast.arg]:
    return [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs]


def _argument(call: ast.Call, fn: Func, name: str) -> ast.expr | None:
    """What a call passes for parameter `name` of `fn` (its default when left out)."""
    if kw := next((k.value for k in call.keywords if k.arg == name), None):
        return kw
    positional = [a.arg for a in [*fn.args.posonlyargs, *fn.args.args]]
    if name in positional and (i := positional.index(name)) < len(call.args):
        return call.args[i]
    defaults = dict(zip(reversed(positional), reversed(fn.args.defaults), strict=False))
    defaults |= {a.arg: d for a, d in zip(fn.args.kwonlyargs, fn.args.kw_defaults, strict=True) if d is not None}
    return defaults.get(name)


def resolve(pkg: Package, expr: ast.expr | None, fn: Func | None, depth: int = 0) -> set[str | None]:
    """Every string `expr` can be inside `fn`; None in the set = something could not be read."""
    if expr is None or depth > MAX_DEPTH:
        return {None}
    if isinstance(expr, ast.Constant):
        return {expr.value} if isinstance(expr.value, str) else {None}
    if isinstance(expr, ast.IfExp):
        return resolve(pkg, expr.body, fn, depth + 1) | resolve(pkg, expr.orelse, fn, depth + 1)
    if isinstance(expr, ast.JoinedStr):
        parts = [resolve(pkg, v.value if isinstance(v, ast.FormattedValue) else v, fn, depth + 1) for v in expr.values]
        return {None if None in combo else "".join(str(c) for c in combo) for combo in itertools.product(*parts)}
    if isinstance(expr, ast.Name):
        return _name(pkg, expr.id, fn, depth)
    return {None}


def _reaches(pkg: Package, file: str, fn: Func) -> bool:
    """A call in `file` means the function of that name defined there, if there is one (two files may each have a _tell)."""
    own = [f for f in pkg.funcs[fn.name] if pkg.file_of[id(f)] == file]
    return fn in own or not own


def _name(pkg: Package, name: str, fn: Func | None, depth: int) -> set[str | None]:
    if fn is not None:
        local: dict[str, list[ast.expr]] = defaultdict(list)
        for node in ast.walk(fn):
            if isinstance(node, ast.Assign):
                _assign(local, node)
        if local.get(name):
            return set().union(*(resolve(pkg, v, fn, depth + 1) for v in local[name]))
        if any(a.arg == name for a in _params(fn)):
            out: set[str | None] = set()
            for file, _, caller, call in pkg.calls:
                if _called(call) == fn.name and caller is not fn and _reaches(pkg, file, fn):
                    out |= resolve(pkg, _argument(call, fn, name), caller, depth + 1)
            return out
    if name in pkg.consts:
        return set().union(*(resolve(pkg, v, None, depth + 1) for v in pkg.consts[name]))
    return {None}


def kinds_of(folder: pathlib.Path) -> tuple[dict[str, set[str]], list[str]]:
    """({kind: places that send it}, places whose kind could not be read) of one module folder."""
    pkg = load(folder)
    found: dict[str, set[str]] = defaultdict(set)
    unread: list[str] = []
    for file, line, fn, call in pkg.calls:
        core = isinstance(call.func, ast.Attribute) and ast.unparse(call.func) == "notify.notify"
        ours = folder.name == "notifications" and _called(call) == "deliver"
        if not (core or ours or _called(call) in pkg.senders[file]):
            continue
        for kind in resolve(pkg, call.args[2] if len(call.args) > 2 else None, fn):
            if kind is None:
                unread.append(f"{folder.name}/{file}:{line}")
            else:
                found[kind].add(f"{folder.name}/{file}:{line}")
    return found, unread


def all_kinds() -> tuple[dict[str, set[str]], list[str]]:
    found: dict[str, set[str]] = defaultdict(set)
    unread: list[str] = []
    for folder in sorted(p for p in (ROOT / "modules").iterdir() if (p / "__init__.py").exists()):
        some, bad = kinds_of(folder)
        unread += bad
        for k, places in some.items():
            found[k] |= places
    return found, unread
