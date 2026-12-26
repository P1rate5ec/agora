"""Feature modules never treat a failed safety check as "allowed".

Moderation (blocks, the contact rule, the content filter, rate limits) and requests (connections) are launch-core
modules and always present, so nothing may swallow an error from them. Static check: no `try` block that imports
`agora.modules.moderation` or `agora.modules.requests` has an `except ImportError`/`except Exception` handler that
does not re-raise. A behaviour check on a few call sites follows.
"""
import ast
import pathlib

import pytest

MODULES = pathlib.Path(__file__).resolve().parents[2] / "agora" / "modules"
GUARDED = ("agora.modules.moderation", "agora.modules.requests")
SCOPE = ["agents", "anomaly", "assists", "blindvalidation", "bots", "byoagent", "coldread", "coopmodel", "datafinder", "favorloops", "fieldverdict", "folklore", "frontdesk", "ftlabs", "handover", "houseexam", "ifwevanish", "labrefs", "ledger", "makingof", "manyhands", "missingpiece", "nearmiss", "neutralground", "outsideear", "outsidetesters", "overmyshoulder", "paperrooms", "passport", "pilotmatch", "proam", "publishing", "raceradar", "referee", "rosetta", "score", "settleit", "signedskills", "tally", "tickles", "travelinganalysis", "workspaces"]


def _imports_guarded(body: list[ast.stmt]) -> bool:
    for node in ast.walk(ast.Module(body=body, type_ignores=[])):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith(GUARDED):
            return True
    return False


def _swallows(handler: ast.ExceptHandler) -> bool:
    names = {n.id for n in ast.walk(handler.type) if isinstance(n, ast.Name)} if handler.type is not None else {"BaseException"}
    if not names & {"ImportError", "ModuleNotFoundError", "Exception", "BaseException"}:
        return False
    return not any(isinstance(n, ast.Raise) for n in ast.walk(handler))


def test_no_feature_module_swallows_a_failed_safety_import():
    bad: list[str] = []
    for mod in SCOPE:
        for path in sorted((MODULES / mod).rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Try) and _imports_guarded(node.body) and any(_swallows(h) for h in node.handlers):
                    bad.append(f"{path.relative_to(MODULES)}:{node.lineno}")
    assert not bad, f"safety check that fails open: {bad}"


def _boom(*_a, **_k):
    raise RuntimeError("moderation is down")


def test_a_broken_block_check_is_an_error_not_a_pass(db, make_user, monkeypatch):
    from agora.modules.agents import approvals, personal
    from agora.modules.assists import safety as assists
    from agora.modules.moderation import api as moderation
    from agora.modules.tickles import service as tickles

    a, b = make_user("A"), make_user("B")
    monkeypatch.setattr(moderation, "is_blocked", _boom)
    monkeypatch.setattr(moderation, "check_text", _boom)
    for call in (lambda: personal._blocked(db, a.id, b.id), lambda: approvals._blocked(db, a.id, b.id),
                 lambda: assists.is_blocked(db, a.id, b.id), lambda: approvals.screen_text("hello there"),
                 lambda: tickles._check_text("hello there")):
        with pytest.raises(RuntimeError):
            call()
    assert tickles._blocked(db, a.id, b.id) is True  # this one answers "blocked" instead of raising: also closed
