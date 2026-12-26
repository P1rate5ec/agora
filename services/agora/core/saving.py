"""Save before answering. FastAPI runs the code after `yield` of a normal dependency once the response is on its way,
so the commit in `get_db` alone would let a member read "done" for a change the database then refused, or reload
before it is visible. `create_app` puts `save_before_answer` on every route: it commits as soon as the endpoint's
answer is built, and a failed commit becomes an error answer. Work that waits for the commit but not for the member
(side effects, event delivery) still runs after the answer, on `get_db`'s own last commit; a crash in between loses
nothing, because those rows are saved and the worker runs them.
"""
from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends
from sqlalchemy.orm import Session

from . import events, sideeffects
from .db import get_db

_AFTER_ANSWER = (sideeffects._PENDING, events._PENDING)


def save_now(db: Session) -> None:
    """Commit, leaving what the after-commit hooks would do for the session's next commit."""
    waiting = {key: db.info.pop(key) for key in _AFTER_ANSWER if key in db.info}
    db.commit()
    db.info.update(waiting)


def _saving(db: Session = Depends(get_db)) -> Iterator[None]:
    yield  # an endpoint that raised is re-raised here: nothing is saved, and get_db rolls back
    save_now(db)


# scope="function": ends after the endpoint's answer is built and before its first byte is sent.
save_before_answer = Depends(_saving, scope="function")
