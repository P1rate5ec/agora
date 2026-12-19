"""Untrusted text never goes in a system prompt: every model call site passes fixed instructions.

Static check over all modules: the `system` argument of `ask_llm` / `call_llm` / `llmgate.ask` must be a string
literal, a module constant, a pass-through parameter named `system`, or `rt.system_prompt(<one of those>)`. An
f-string, a concatenation with a variable, `.format(...)` or `%` there fails the test.
"""
import ast
import pathlib

MODULES = pathlib.Path(__file__).resolve().parents[2] / "agora" / "modules"
CALLS = {"ask_llm": 3, "call_llm": None, "ask": 3, "_ask": 3}  # positional index of `system` (None: keyword only)


def _consts(tree: ast.Module) -> set[str]:
    """Names bound at module level, or in a function, to a plain string literal (implicit concatenation included)."""
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            out |= {t.id for t in node.targets if isinstance(t, ast.Name)}
    return out


def _fixed(node: ast.expr, consts: set[str]) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return True
    if isinstance(node, ast.Name):
        return node.id in consts or node.id == "system" or node.id.isupper()
    if isinstance(node, ast.Attribute):  # module.CONSTANT
        return node.attr.isupper()
    if isinstance(node, ast.IfExp):
        return _fixed(node.body, consts) and _fixed(node.orelse, consts)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "system_prompt":
        return len(node.args) == 1 and _fixed(node.args[0], consts)
    return False


def _system_args(tree: ast.Module):
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        if name not in CALLS:
            continue
        kw = next((k.value for k in node.keywords if k.arg == "system"), None)
        if kw is not None:
            yield node.lineno, kw
        elif name in ("ask_llm",) and len(node.args) > 3:
            yield node.lineno, node.args[3]


def test_every_system_prompt_is_fixed_text():
    bad: list[str] = []
    seen = 0
    for path in sorted(MODULES.rglob("*.py")):
        tree = ast.parse(path.read_text())
        consts = _consts(tree)
        for lineno, arg in _system_args(tree):
            seen += 1
            if not _fixed(arg, consts):
                bad.append(f"{path.relative_to(MODULES)}:{lineno}")
    assert seen >= 15, "the scan found too few model call sites: the call names probably changed"
    assert not bad, f"system prompt built from non-fixed text at: {bad}"


def test_the_check_catches_interpolation():
    tree = ast.parse('def f(db, name):\n    return api.ask_llm(db, None, "p", f"You serve {name}", [])\n')
    (_, arg), = list(_system_args(tree))
    assert not _fixed(arg, _consts(tree))
