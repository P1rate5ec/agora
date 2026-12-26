"""One row in every table of every module, owned by one member and their group, with a marker in every text.

No module has to describe its objects here: the columns' names and defaults say what a row needs. Rows built this way are
plainer than real ones (the replay plugin uses real ones), but every table has one, including tomorrow's."""
from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, LargeBinary, String, Text

from agora.core.db import Base, EmbeddingType, JSONType
from agora.core.ids import new_id, utcnow

MARK = "zqmark"
CORE = {"users", "groups", "group_members", "event_log", "event_outbox", "core_job_runs", "core_side_effects"}
_PERSON = re.compile(r"(^|_)(user|owner|author|creator|member|asker|giver|helper|requester|sender|recipient|reviewer|reporter|"
                     r"proposer|seller|buyer|tester|editor|actor|subject|initiator|target|contact|mentor|poster|voter|host|guest|"
                     r"candidate|expert|person|inviter|invitee|applicant|payer|payee|learner|teacher|a|b)_id$|_by$|^(user|owner)_[ab]$")
_LATER = re.compile(r"expires|until|due|deadline|closes|ends|release|retain|delete_after")
_ENDED = re.compile(r"revoked|deleted|removed|left|ended|closed|withdrawn|retired|used|erased|cancel|archived|resolved|declined|"
                    r"expired_at|completed|finished|taken_down|hidden|dismissed|read_at|purged|blocked")


@dataclass
class World:
    owner: str
    group: str
    ids: dict[str, str] = field(default_factory=dict)  # table -> row id
    failed: dict[str, str] = field(default_factory=dict)


def tables() -> dict[str, Any]:
    return {m.local_table.name: m.class_ for m in Base.registry.mappers if m.local_table.name not in CORE}


def module_of(cls: type) -> str:
    parts = cls.__module__.split(".")
    return parts[2] if parts[:2] == ["agora", "modules"] else "core"


def stems(table: str, cls: type) -> set[str]:
    """Names a column or path parameter may use for this table: publishing_manuscripts -> manuscript, ms."""
    short = table.removeprefix(module_of(cls) + "_").split("_", 0)[0]
    one = re.sub(r"ies$", "y", short) if short.endswith("ies") else short.rstrip("s")
    words = one.split("_")
    camel = [w.lower() for w in re.findall(r"[A-Z][a-z]+", cls.__name__)]
    return {one, words[-1], "".join(w[0] for w in words if w), *("_".join(camel[i:]) for i in range(len(camel)))} - {""}


def _default(col) -> tuple[bool, Any]:
    d = col.default
    if d is None or not (d.is_scalar or d.is_callable):
        return False, None
    if d.is_scalar:
        return True, d.arg
    try:
        return True, d.arg(None)
    except TypeError:
        return True, d.arg()


def _value(col, table: str, cls: type, world: World, by_stem: dict[tuple[str, str], str]) -> Any:
    name, typ, mod = col.name, col.type, module_of(cls)
    if name == "group_id" or name.endswith("_group_id") or name in ("group_a", "group_b"):
        return world.group
    if _PERSON.search(name) and not isinstance(typ, DateTime | Date):
        return world.owner
    if name.endswith("_id") and (other := by_stem.get((mod, name.removesuffix("_id")))):
        return world.ids[other]
    if isinstance(typ, DateTime):
        if _LATER.search(name):
            return utcnow() + timedelta(days=3)
        if col.nullable and _ENDED.search(name):
            return None
        return utcnow() - timedelta(hours=1)
    if isinstance(typ, Date):
        return utcnow().date()
    has, value = _default(col)
    if isinstance(typ, JSONType | JSON):
        return value if has else {}
    if has and value not in ("", None):
        return value
    if isinstance(typ, Boolean):
        return False
    if isinstance(typ, Integer | Float):
        return 1
    if isinstance(typ, EmbeddingType):
        return None if col.nullable else [0.0] * 256
    if isinstance(typ, String) and name.endswith("_key"):
        return base64.b64encode(MARK.encode()).decode()
    if isinstance(typ, LargeBinary):
        return MARK.encode()
    if isinstance(typ, String | Text):
        return f"{MARK} {table}.{name}"[: getattr(typ, "length", None) or 200]
    return value


def seed(db, owner_id: str, group_id: str) -> World:
    world = World(owner_id, group_id)
    todo = tables()
    world.ids = {t: new_id() for t in todo}
    by_stem: dict[tuple[str, str], str] = {}
    for t, cls in sorted(todo.items(), key=lambda kv: len(kv[0])):
        for s in stems(t, cls):
            by_stem.setdefault((module_of(cls), s), t)
    for t, cls in todo.items():
        row = {}
        for col in cls.__table__.columns:
            if col.name == "id":
                row["id"] = world.ids[t]
                continue
            row[col.name] = _value(col, t, cls, world, by_stem)
        try:
            with db.begin_nested():
                db.execute(cls.__table__.insert().values({cls.__table__.c[k]: v for k, v in row.items()}))
        except Exception as exc:  # noqa: BLE001 - counted by the test, which allows only a few
            world.failed[t] = f"{type(exc).__name__}: {str(exc)[:160]}"
    for t in world.failed:  # only now: other rows point at it
        world.ids.pop(t)
    db.commit()
    return world
