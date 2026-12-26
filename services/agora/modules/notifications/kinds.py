"""The declared table of notification kinds (`data/kinds.json`), read once.

Every kind the backend can send is listed there with what the rest of Agora needs to know about it: the module it
belongs to, the category and the switch a member turns it off with, the icon, where it leads, whether it is private
outside the app and whether it can be switched off at all. A test compares the table with the source (kindscan.py) in
both directions, and `scripts/notification_kinds.py` writes the web app's copy from it.

A kind that is not in the table still works (it falls under its module's row, or a neutral default), so a mistake never
loses a member's notification; the test makes sure it does not stay that way."""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote

PATH = Path(__file__).parent / "data" / "kinds.json"
STAFF = "staff"
_FIELD = re.compile(r"\{([a-z_]+)\}")
_SAFE = "!~*'()"  # what encodeURIComponent leaves alone, so web and server write the same address


@dataclass(frozen=True)
class Kind:
    name: str
    module: str | None  # None: unknown kind
    category: str = "account"
    icon: str = "bell"
    switch: str | None = None  # the preference key members turn it off with; None = no switch
    to: tuple[str, ...] = ()  # addresses in the web app; the first whose ids are all in `data` is used
    private: bool = False  # outside the app (push, e-mail) only a neutral line
    locked: tuple[str, ...] = ()  # channels that stay on whatever the member chose
    declared: bool = True


@dataclass(frozen=True)
class Table:
    categories: tuple[str, ...]
    pages: Mapping[str, str]  # first part of a web address -> the module that must be on for it
    kinds: Mapping[str, Kind]
    prefixes: tuple[tuple[str, Kind], ...]  # longest first


def _kind(name: str, module: str, row: Mapping[str, Any], declared: bool = True) -> Kind:
    return Kind(name, module, row["category"], row["icon"], row.get("switch"), tuple(row["to"]),
                bool(row.get("private")), tuple(row.get("locked", ())), declared)


@lru_cache(maxsize=1)
def table() -> Table:
    raw = json.loads(PATH.read_text(encoding="utf-8"))
    kinds: dict[str, Kind] = {}
    prefixes: list[tuple[str, Kind]] = []
    for module, row in raw["modules"].items():
        kinds |= {name: _kind(name, module, {**row, **own}) for name, own in row["kinds"].items()}
        prefix = row.get("prefix", f"{module}.")
        if prefix:
            prefixes.append((prefix, _kind(prefix, module, row, declared=False)))
    prefixes.sort(key=lambda p: -len(p[0]))
    return Table(tuple(raw["categories"]), raw["pages"], kinds, tuple(prefixes))


def spec(kind: str) -> Kind:
    """What is declared about `kind`: its own row, else its module's, else a neutral default."""
    kind = kind or ""
    t = table()
    if known := t.kinds.get(kind):
        return known
    return next((row for prefix, row in t.prefixes if kind.startswith(prefix)), Kind(kind, None, declared=False))


def category(kind: str) -> str:
    return spec(kind).category


def aliases() -> tuple[dict[str, str], dict[str, str]]:
    """({kind: module}, {prefix: module}) for kinds that are not named `<module>` or `<module>.<x>`."""
    t = table()
    exact = {k: s.module for k, s in t.kinds.items() if s.module and k != s.module and not k.startswith(f"{s.module}.")
             and not any(k.startswith(p) and row.module == s.module for p, row in t.prefixes)}
    return exact, {p: row.module for p, row in t.prefixes if row.module and p != f"{row.module}."}


def switches() -> dict[str, Kind]:
    """{preference key: one kind it stands for}, in the order of the table (what settings screens list)."""
    out: dict[str, Kind] = {}
    for s in table().kinds.values():
        if s.switch:
            out.setdefault(s.switch, s)
    return out


# ---- where a notification leads --------------------------------------------------------------------------------

def _filled(template: str, data: Mapping[str, Any]) -> str | None:
    values = {name: data.get(name) for name in _FIELD.findall(template)}
    if any(not isinstance(v, str | int) or isinstance(v, bool) or v == "" for v in values.values()):
        return None
    return _FIELD.sub(lambda m: quote(str(values[m.group(1)]), safe=_SAFE), template)


def same_site(path: Any) -> str | None:
    """`path` when it is an address inside Agora ("/x", never "//host", a backslash or another site), else None."""
    ok = isinstance(path, str) and path.startswith("/") and not path.startswith("//") and "\\" not in path \
        and not any(ord(c) < 33 for c in path)
    return path if ok else None


def page_module(path: str) -> str | None:
    """The module a web address needs (None: a page of the core that is always there)."""
    return table().pages.get(re.split(r"[/?#]", path[1:], maxsplit=1)[0])


def link(kind: str, data: Mapping[str, Any] | None, usable: Iterable[str] | None = None) -> str | None:
    """The page of the web app this notification opens, or None. The sender's own `data.link` wins; then the first
    address of the table whose ids are there. With `usable` (the modules this member may use) an address of any other
    module is passed over, so an old notification never opens a page that is not there."""
    data = data or {}
    on = None if usable is None else set(usable)

    def open_(path: str) -> bool:
        module = page_module(path)
        return on is None or module is None or module in on

    own = same_site(data.get("link"))
    if own and open_(own):
        return own
    if own and page_module(own) == spec(kind).module:
        return None
    return next((p for t in spec(kind).to if (p := _filled(t, data)) and open_(p)), None)
