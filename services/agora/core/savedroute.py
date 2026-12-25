"""Routes that save before they answer: `APIRouter(route_class=SavedRoute)`.

`get_db` commits after the response is on its way. That is too late for anything the caller uses at once: a key, a
secret, the id of something that runs in the background. With this class every changing route (not GET) commits first
and a failed commit is an error answer, not a success that never happened. Side effects still run after the answer.
"""
from __future__ import annotations

import functools
import inspect
from collections.abc import Callable
from typing import Any

from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from .sideeffects import commit_first


def _saving(endpoint: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(endpoint)
    def run(*args: Any, **kwargs: Any) -> Any:
        out = endpoint(*args, **kwargs)
        db = kwargs.get("db")
        if isinstance(db, Session):
            commit_first(db)
        return out

    run.__agora_saves__ = True  # type: ignore[attr-defined]
    return run


class SavedRoute(APIRoute):
    """Plain (not async) endpoints whose session parameter is called `db`; return data, not rows."""

    def __init__(self, path: str, endpoint: Callable[..., Any], *, methods: Any = None, **kw: Any) -> None:
        changes = bool({m.upper() for m in methods or ("GET",)} - {"GET", "HEAD", "OPTIONS"})
        if changes and not inspect.iscoroutinefunction(endpoint) and not hasattr(endpoint, "__agora_saves__"):
            endpoint = _saving(endpoint)
        super().__init__(path, endpoint, methods=methods, **kw)
