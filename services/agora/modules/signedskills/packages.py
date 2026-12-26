"""What a skill package may contain. The checked package is what gets hashed and signed, so everything in it has one
JSON form in every language: text, whole numbers, true/false, lists and objects; no fractions."""
from __future__ import annotations

from typing import Any

from agora.core.errors import BadRequest

from . import regexbox

MAX_TESTS = 20
MAX_WORDS = 10
_MAX_INT = 2**53 - 1


def _text(v: Any, what: str, limit: int, required: bool = False) -> str:
    if v is None:
        v = ""
    if not isinstance(v, str):
        raise BadRequest(f"{what} must be text")
    v = v.replace("\r\n", "\n").strip()
    if any((ord(c) < 32 and c not in "\n\t") or 0xD800 <= ord(c) < 0xE000 for c in v):
        raise BadRequest(f"{what} contains characters that cannot be stored")
    if len(v) > limit:
        raise BadRequest(f"{what} is too long (at most {limit} characters)")
    if required and not v:
        raise BadRequest(f"{what} is required")
    return v


def _words(v: Any, what: str) -> list[str]:
    if v is None:
        return []
    if not isinstance(v, list):
        raise BadRequest(f"{what} must be a list of words or phrases")
    out = [w for w in (_text(x, what, 200) for x in v) if w]
    if len(out) > MAX_WORDS:
        raise BadRequest(f"{what}: at most {MAX_WORDS} words or phrases")
    return out


def _expect(e: Any, label: str) -> dict[str, Any]:
    if not isinstance(e, dict):
        raise BadRequest(f"{label}: say what the answer must look like")
    unknown = sorted(str(k)[:40] for k in set(e) - {"contains", "not_contains", "regex", "max_chars"})
    if unknown:
        raise BadRequest(f"{label}: unknown check {', '.join(unknown)}")
    out: dict[str, Any] = {}
    if words := _words(e.get("contains"), f"{label}: words that must appear"):
        out["contains"] = words
    if words := _words(e.get("not_contains"), f"{label}: words that must not appear"):
        out["not_contains"] = words
    if pattern := _text(e.get("regex"), f"{label}: pattern", regexbox.MAX_PATTERN):
        on_nothing = regexbox.search(pattern, "")
        if on_nothing in ("invalid", "slow"):
            raise BadRequest(f"{label}: the pattern is not a valid regular expression")
        if on_nothing == "match":
            raise BadRequest(f"{label}: the pattern also matches an empty answer, so it checks nothing")
        out["regex"] = pattern
    n = e.get("max_chars")
    if n not in (None, ""):
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 20000:
            raise BadRequest(f"{label}: the longest answer must be a whole number from 1 to 20000")
        out["max_chars"] = n
    if not out:
        raise BadRequest(f"{label}: add at least one check, for example a word the answer must contain")
    if clash := {w.lower() for w in out.get("contains", [])} & {w.lower() for w in out.get("not_contains", [])}:
        raise BadRequest(f"{label}: \"{min(clash)}\" cannot be both required and forbidden")
    return out


def _tests(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        raise BadRequest("add at least one test")
    if len(raw) > MAX_TESTS:
        raise BadRequest(f"at most {MAX_TESTS} tests")
    out: list[dict[str, Any]] = []
    names: set[str] = set()
    for i, t in enumerate(raw, 1):
        if not isinstance(t, dict):
            raise BadRequest(f"test {i} is not readable")
        name = _text(t.get("name"), f"test {i}: name", 120) or f"Test {i}"
        if name.lower() in names:
            raise BadRequest(f"two tests are called \"{name}\"")
        names.add(name.lower())
        out.append({"name": name, "input": _text(t.get("input"), f"test {i}: question", 4000, required=True),
                    "expect": _expect(t.get("expect"), f"test {i}")})
    if not any(t["expect"].keys() & {"contains", "regex"} for t in out):
        raise BadRequest("at least one test must say what a good answer contains; an empty answer would pass these")
    return out


def _plain_json(x: Any, depth: int = 0) -> None:
    if depth > 8:
        raise BadRequest("tools are nested too deeply")
    if isinstance(x, dict):
        for k, v in x.items():
            _text(k, "tools", 200)
            _plain_json(v, depth + 1)
    elif isinstance(x, list):
        for v in x:
            _plain_json(v, depth + 1)
    elif isinstance(x, str):
        if x != _text(x, "tools", 4000):
            raise BadRequest("tools: remove spaces and line breaks at the start or end of texts")
    elif x is None or isinstance(x, bool):
        return
    elif not isinstance(x, int) or abs(x) > _MAX_INT:
        raise BadRequest("tools may hold text, whole numbers and true/false only")


def validate(pkg: dict[str, Any]) -> dict[str, Any]:
    tools = pkg.get("tools") or []
    if not isinstance(tools, list) or len(tools) > 20 or not all(isinstance(t, dict) for t in tools):
        raise BadRequest("tools must be a list of at most 20 descriptions")
    _plain_json(tools)
    return {
        "name": " ".join(_text(pkg.get("name"), "name", 120, required=True).split()),
        "description": _text(pkg.get("description"), "description", 2000),
        "changes": _text(pkg.get("changes"), "what changed", 1000),
        "instructions": _text(pkg.get("instructions"), "instructions", 20000, required=True),
        "tools": tools,
        "tests": _tests(pkg.get("tests")),
    }
