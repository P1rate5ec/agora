"""Route lookup that does not slow down with every module added.

The framework tries every route of every included router in turn, so with 80 modules a call to a late one (`requests`,
`search`) spent milliseconds of processor time on patterns of other modules, and the first call after a restart built
the routes of all modules at once (seconds). `narrow` lets each module's router be skipped on its path prefix alone;
`warm` builds the routes of the modules in use while the server starts, before anybody waits for them.

Both only read what the framework already holds and fall back to its own behaviour when it looks different."""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from typing import Any

from fastapi import FastAPI
from starlette._utils import get_route_path
from starlette.routing import Match

log = logging.getLogger("agora.routing")
NARROWED = "agora_prefixes"


def _heads(router: Any, prefix: str) -> Iterator[str]:
    """The fixed beginning (up to the first parameter) of every path under `router`."""
    for r in router.routes:
        inner = getattr(r, "original_router", None)
        if inner is not None:
            yield from _heads(inner, prefix + r.include_context.prefix)
        else:
            yield (prefix + r.path).split("{", 1)[0]


def _shortest(heads: set[str]) -> tuple[str, ...]:
    """Without the ones another one already covers."""
    out: list[str] = []
    for h in sorted(heads):
        if not out or not h.startswith(out[-1]):
            out.append(h)
    return tuple(out)


def narrow(app: FastAPI) -> int:
    """Skip an included router at once when the path cannot be one of its routes. Returns how many were narrowed."""
    n = 0
    for route in app.router.routes:
        inner = getattr(route, "original_router", None)
        if inner is None or hasattr(route, NARROWED):
            continue
        try:
            prefixes = _shortest(set(_heads(inner, route.include_context.prefix)))
            if not prefixes or "" in prefixes:
                continue
            setattr(route, NARROWED, prefixes)
            route.matches = _guarded(route.matches, prefixes)
            n += 1
        except AttributeError:  # another framework version: every route is tried in turn, as before
            log.warning("routes could not be narrowed", exc_info=True)
            return n
    return n


def _guarded(matches: Callable[[Any], Any], prefixes: tuple[str, ...]) -> Callable[[Any], Any]:
    def guarded(scope: Any) -> Any:
        if not get_route_path(scope).startswith(prefixes):
            return Match.NONE, {}
        return matches(scope)

    return guarded


def warm(app: FastAPI, wanted: Callable[[str], bool]) -> int:
    """Build the routes of the routers whose first path `wanted` accepts. Returns how many routers were built."""
    n = 0
    for route in app.router.routes:
        build, prefixes = getattr(route, "effective_route_contexts", None), getattr(route, NARROWED, ())
        if build is not None and prefixes and wanted(prefixes[0]):
            for _ in build():
                pass
            n += 1
    return n
