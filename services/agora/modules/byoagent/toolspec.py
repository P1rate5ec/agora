"""What a tool is, and checking what an AI sends against a tool's input schema (a small part of JSON Schema: the
part our own schemas use), with messages that say which field is wrong."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from agora.core import release
from agora.core.auth import Principal

from .service import AgentPrincipal


class ToolError(Exception):
    """Reported to the agent as an MCP tool error (isError), not as a protocol error."""


Fn = Callable[[Session, AgentPrincipal, dict], dict]
STR, INT, BOOL = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}


def obj(props: dict[str, Any], required: list[str] | None = None, extra: bool = False) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": extra}


def text(description: str, limit: int, minimum: int = 1) -> dict[str, Any]:
    return {"type": "string", "description": description, "minLength": minimum, "maxLength": limit}


def number(description: str, low: int, high: int) -> dict[str, Any]:
    return {"type": "integer", "description": description, "minimum": low, "maximum": high}


def listing(key: str, item: dict[str, Any], **more: Any) -> dict[str, Any]:
    """Output schema of a tool that returns a marked list."""
    return obj({"untrusted_content": BOOL, "notice": STR, key: {"type": "array", "items": item}, **more},
               ["untrusted_content", "notice", key], extra=True)


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    scope: str
    description: str
    fn: Fn
    schema: dict[str, Any] = field(default_factory=lambda: obj({}))
    output: dict[str, Any] = field(default_factory=lambda: obj({}, extra=True))
    read_only: bool = True
    open_world: bool = False  # reaches people outside the member's own data (posts, tells another member's AI)
    needs: tuple[str, ...] = ()  # modules that must be switched on for the owner
    ready: Callable[[], bool] | None = None  # the owning module offers what this tool needs

    def available(self, p: AgentPrincipal) -> bool:
        """An AI gets what its owner may use themselves: a module still in testing works only for owners in the test."""
        owner = Principal(user_id=p.owner_id, roles=set(), is_agent=False)
        return all(release.is_running(m) and release.may_use(m, owner) for m in self.needs) and (self.ready is None or self.ready())

    def annotations(self) -> dict[str, Any]:
        """Nothing here deletes or overwrites, so destructive is always False; writes are not idempotent."""
        return {"title": self.title, "readOnlyHint": self.read_only, "destructiveHint": False,
                "idempotentHint": self.read_only, "openWorldHint": self.open_world}


def offers(module: str, *names: str) -> Callable[[], bool]:
    """True when `agora.modules.<module>.api` has all of these functions."""
    def check() -> bool:
        import importlib

        try:
            api = importlib.import_module(f"agora.modules.{module}.api")
        except ImportError:
            return False
        return all(callable(getattr(api, n, None)) for n in names)

    return check


_TYPES = {"string": str, "integer": int, "boolean": bool, "array": list, "object": dict, "number": (int, float), "null": type(None)}
_WORDS = {"string": "text", "integer": "a whole number", "boolean": "true or false", "array": "a list", "object": "an object",
          "number": "a number", "null": "empty"}


def _is(value: Any, kind: str) -> bool:
    if isinstance(value, bool):
        return kind == "boolean"
    return isinstance(value, _TYPES[kind])  # type: ignore[arg-type]


def problem(schema: dict[str, Any], value: Any, name: str = "") -> str | None:
    """The first thing wrong with `value`, in plain words, or None."""
    label = f'"{name}"' if name else "the arguments"
    kinds = schema.get("type")
    kinds = [kinds] if isinstance(kinds, str) else kinds or []
    if kinds and not any(_is(value, k) for k in kinds):
        return f"{label} must be {' or '.join(_WORDS[k] for k in kinds)}"
    if "enum" in schema and value not in schema["enum"]:
        return f"{label} must be one of: {', '.join(map(str, schema['enum']))}"
    if isinstance(value, str):
        if len(value.strip()) < schema.get("minLength", 0):
            return f"{label} is required" if schema["minLength"] == 1 else f"{label} needs at least {schema['minLength']} characters"
        if len(value) > schema.get("maxLength", 1 << 30):
            return f"{label} is too long: at most {schema['maxLength']} characters"
    if isinstance(value, int) and not isinstance(value, bool):
        low, high = schema.get("minimum"), schema.get("maximum")
        if (low is not None and value < low) or (high is not None and value > high):
            return f"{label} must be between {low} and {high}"
    if isinstance(value, list):
        if len(value) > schema.get("maxItems", 1 << 30):
            return f"{label} holds too many items: at most {schema['maxItems']}"
        for i, item in enumerate(value):
            if (bad := problem(schema.get("items", {}), item, f"{name}[{i}]")) is not None:
                return bad
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for k in schema.get("required", []):
            if k not in value:
                return f'"{k}" is required'
        for k, v in value.items():
            if k in props:
                if (bad := problem(props[k], v, k)) is not None:
                    return bad
            elif schema.get("additionalProperties") is False:
                known = ", ".join(props) or "none"
                return f"unknown argument; this tool takes: {known}"
    return None


def check_args(tool: Tool, args: dict[str, Any]) -> dict[str, Any]:
    """The arguments to use: null optional values are dropped (many AIs send them), then everything is checked."""
    required = set(tool.schema.get("required", []))
    args = {k: v for k, v in args.items() if v is not None or k in required}
    bad = problem(tool.schema, args)
    if bad is not None:
        raise ToolError(bad)
    return args
