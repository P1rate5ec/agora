"""Settings of an installed bot: a small schema the apps can render as a form, and its validation.

Every bot has a tuple of `Field`s. `clean` accepts only those keys, checks types and sizes, and turns `None` into
"back to the default" (the key is dropped). Errors are plain sentences for the group admin (HTTP 400)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from agora.core.errors import BadRequest

TOPIC_MAX = 60  # the chat topic limit


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    type: str  # text | list | boolean | choice
    help: str = ""
    default: Any = None
    max_length: int = 60
    max_items: int = 8
    options: tuple[tuple[Any, str], ...] = ()

    def view(self) -> dict[str, Any]:
        d: dict[str, Any] = {"key": self.key, "label": self.label, "help": self.help, "type": self.type,
                             "default": list(self.default) if isinstance(self.default, tuple) else self.default}
        if self.type in ("text", "list"):
            d["max_length"] = self.max_length
        if self.type == "list":
            d["max_items"] = self.max_items
        if self.type == "choice":
            d["options"] = [{"value": v, "label": label} for v, label in self.options]
        return d


def topic_field(default: str = "bots") -> Field:
    return Field("topic", "Topic for its posts", "text", "Scheduled posts go to this topic in the group's chat.",
                 default, TOPIC_MAX)


def _text(f: Field, value: Any) -> str:
    if not isinstance(value, str):
        raise BadRequest(f"{f.label}: write text")
    out = " ".join(value.split())
    if len(out) > f.max_length:
        raise BadRequest(f"{f.label}: at most {f.max_length} characters")
    return out


def _one(f: Field, value: Any) -> Any:
    if f.type == "text":
        return _text(f, value) or None
    if f.type == "boolean":
        if not isinstance(value, bool):
            raise BadRequest(f"{f.label}: choose on or off")
        return value
    if f.type == "choice":
        hit = next((v for v, _ in f.options if not isinstance(value, bool) and (v == value or str(v) == value)), None)
        if hit is None:
            raise BadRequest(f"{f.label}: choose one of {', '.join(label for _, label in f.options)}")
        return hit
    if not isinstance(value, list | tuple):
        raise BadRequest(f"{f.label}: give a list")
    items: list[str] = []
    for v in value:
        t = _text(f, v)
        if t and t.lower() not in (i.lower() for i in items):
            items.append(t)
    if len(items) > f.max_items:
        raise BadRequest(f"{f.label}: at most {f.max_items}")
    return items or None


def clean(fields: Sequence[Field], config: dict[str, Any] | None, current: dict[str, Any] | None = None) -> dict[str, Any]:
    """`current` with the keys of `config` applied. Unknown keys and wrong values raise BadRequest."""
    by_key = {f.key: f for f in fields}
    out = {k: v for k, v in (current or {}).items() if k in by_key}
    for key, value in (config or {}).items():
        f = by_key.get(key)
        if f is None:
            raise BadRequest(f"this bot has no setting called \"{str(key)[:40]}\"")
        new = None if value is None else _one(f, value)
        if new is None:
            out.pop(key, None)
        else:
            out[key] = new
    return out


def value(fields: Sequence[Field], config: dict[str, Any] | None, key: str) -> Any:
    """The setting in force: what the admin chose, else the default."""
    f = next((x for x in fields if x.key == key), None)
    v = (config or {}).get(key)
    return v if v is not None else (f.default if f else None)


def labels(fields: Sequence[Field], config: dict[str, Any] | None) -> list[dict[str, str]]:
    """The settings in words, for the group page."""
    out = []
    for f in fields:
        v = value(fields, config, f.key)
        if f.type == "boolean":
            text = "On" if v else "Off"
        elif f.type == "choice":
            text = next((label for o, label in f.options if o == v), "Not set")
        elif f.type == "list":
            text = ", ".join(v) if v else "Not set"
        else:
            text = v or "Not set"
        out.append({"label": f.label, "value": str(text)})
    return out
