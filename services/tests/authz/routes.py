"""The combined API's real route table for the authorisation tests: method, path template, dependencies, module."""
from __future__ import annotations

import functools
import inspect
import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Route:
    method: str
    path: str  # "/v1/groups/{group_id}"
    deps: frozenset[str]
    module: str
    name: str
    source: str = field(default="", compare=False, repr=False)  # the endpoint's own text

    @property
    def key(self) -> str:
        return f"{self.method} {self.path}"


def _deps(dependant, acc: set[str]) -> set[str]:
    for d in dependant.dependencies:
        acc.add(getattr(d.call, "__name__", str(d.call)))
        _deps(d, acc)
    return acc


def walk(routes, prefix: str = ""):
    """(full path, route) for every route, included routers followed (FastAPI keeps them nested)."""
    for r in routes:
        ctx = getattr(r, "include_context", None)
        if ctx is not None:
            yield from walk(r.original_router.routes, prefix + ctx.prefix)
        elif hasattr(r, "path"):
            yield prefix + r.path, r


def table(app) -> list[Route]:
    out = []
    for path, r in walk(app.routes):
        if not hasattr(r, "dependant"):
            continue  # /docs and /openapi.json: switched by settings.docs_enabled, no data of anyone
        deps = frozenset(_deps(r.dependant, set())) - {"get_db"}
        parts = r.endpoint.__module__.split(".")
        module = parts[2] if parts[:2] == ["agora", "modules"] else "core"
        source = inspect.getsource(r.endpoint)
        out += [Route(m, path, deps, module, r.endpoint.__name__, source)
                for m in sorted(getattr(r, "methods", None) or ["WS"])]
    return out


@functools.lru_cache(maxsize=1)
def all_routes() -> tuple[Route, ...]:
    from agora.main import create_app

    return tuple(table(create_app()))


class Matcher:
    """Concrete path -> template, first match in declaration order (as Starlette routes it)."""

    def __init__(self, routes) -> None:
        self._rx = [(r.method, re.compile("^" + re.sub(r"\\\{\w+(:path)?\\\}", lambda m: "(.+)" if m.group(1) else "([^/]+)",
                                                       re.escape(r.path)) + "$"), r) for r in routes]

    def match(self, method: str, path: str) -> tuple[Route, tuple[str, ...]] | None:
        for m, rx, r in self._rx:
            if m == method and (hit := rx.match(path)):
                return r, hit.groups()
        return None
