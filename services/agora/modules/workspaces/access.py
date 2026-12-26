"""Who may touch a workspace, and which optional parts are switched on. Used by every route file."""
from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.auth import Principal, require_adult_human
from agora.core.errors import Conflict, Forbidden

from .mesh import MeshError
from .models import Workspace
from .providers import ProviderError
from .states import FINISHED_STATES
from .storage import StorageError

AdultHuman = Annotated[Principal, Depends(require_adult_human)]  # renting, topping up, sponsoring: 18+
NOT_YOURS = "workspace not found, or you are not a member of its group"
FLAGS = {"own_server": "AGORA_FLAG_OWN_SERVER", "storage": "AGORA_FLAG_WORKSPACE_STORAGE",
         "sponsors": "AGORA_FLAG_WORKSPACE_SPONSORS"}


def member_ws(db: Session, workspace_id: str, user_id: str, *, admin: bool = False, live: bool = False) -> Workspace:
    """The workspace, for a current member of its group. A workspace that does not exist and one the caller may not
    see give the same answer. `admin`: group admins only. `live`: refuse one that is ending, ended or detached."""
    ws = db.get(Workspace, workspace_id)
    m = groups.membership(db, ws.group_id, user_id) if ws is not None else None
    if ws is None or m is None:
        raise Forbidden(NOT_YOURS)
    if admin and m.role != "admin":
        raise Forbidden("group admins only")
    if live and (ws.state in FINISHED_STATES or ws.state == "ending"):
        raise Conflict("this workspace has ended")
    return ws


def enabled(part: str) -> bool:
    return os.environ.get(FLAGS[part], "0") == "1"


def renting_on() -> bool:
    """A rented server is paid from the group wallet: without the payments feature nobody can order one."""
    from agora.core import release
    return release.is_running("payments")


def features() -> dict[str, bool]:
    return {**{p: enabled(p) for p in FLAGS}, "renting": renting_on()}


def _require(part: str) -> None:
    if not enabled(part):
        raise HTTPException(status_code=404, detail="feature not enabled")


# Route dependencies (in the decorator, so they answer before the caller or the body is looked at).
def own_server_on() -> None:
    _require("own_server")


def storage_on() -> None:
    _require("storage")


def sponsors_on() -> None:
    _require("sponsors")


@contextmanager
def outside_services() -> Iterator[None]:
    """The hosting provider, the private network or the file store did not answer: 503, and the request's own
    changes are rolled back. Never shows the internal error text."""
    try:
        yield
    except ProviderError:
        raise HTTPException(503, "The hosting provider did not answer. Nothing was changed; try again later.") from None
    except MeshError:
        raise HTTPException(503, "The private network did not answer. Nothing was changed; try again later.") from None
    except StorageError:
        raise HTTPException(503, "The file store did not answer. Nothing was changed; try again later.") from None
