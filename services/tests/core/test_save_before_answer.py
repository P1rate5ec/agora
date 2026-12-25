"""A member is told "done" only after the change is saved (agora.core.saving)."""
from __future__ import annotations

import pytest
from fastapi import Depends, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.db import get_db
from agora.core.models import User
from agora.main import create_app


@pytest.fixture
def order(db):
    """An app with small routes on the real stack, and what happened in which order on one request."""
    app, seen = create_app(), []

    def saw_commit(session: Session) -> None:
        if not session.in_nested_transaction():
            seen.append("effects" if session.info.get("test_saved") else "commit")
            session.info["test_saved"] = True

    @app.post("/t/save")
    def save(name: str, db: Session = Depends(get_db)):
        db.info["test_route"] = True
        db.add(User(display_name=name))
        db.flush()
        return {"ok": True}

    @app.post("/t/refuse")
    def refuse(db: Session = Depends(get_db)):
        db.add(User(display_name="Refused"))
        db.flush()
        raise HTTPException(409, "no")

    class Watch:
        def __init__(self, inner):
            self.inner = inner

        async def __call__(self, scope, receive, send):
            async def noted(message):
                if message["type"] == "http.response.start":
                    seen.append(f"answer {message['status']}")
                await send(message)
            await self.inner(scope, receive, noted)

    app.add_middleware(Watch)
    event.listen(Session, "after_commit", saw_commit)
    yield TestClient(app, raise_server_exceptions=False), seen
    event.remove(Session, "after_commit", saw_commit)


def _names(db) -> set[str]:
    db.expire_all()
    return {u.display_name for u in db.query(User)}


def test_the_change_is_saved_before_the_answer_leaves(order, db):
    client, seen = order
    assert client.post("/t/save?name=Kept").status_code == 200
    assert seen.index("commit") < seen.index("answer 200")
    assert "Kept" in _names(db)


def test_a_failed_save_is_an_error_answer(order, db, monkeypatch):
    client, seen = order
    real = Session.commit

    def broken(self):
        if self.info.get("test_route"):
            raise RuntimeError("the database refused")
        return real(self)

    monkeypatch.setattr(Session, "commit", broken)
    assert client.post("/t/save?name=Lost").status_code == 500
    assert "answer 200" not in seen
    monkeypatch.undo()
    assert "Lost" not in _names(db)


def test_a_refused_request_saves_nothing(order, db):
    client, _ = order
    assert client.post("/t/refuse").status_code == 409
    assert "Refused" not in _names(db)


def test_side_effects_run_after_the_answer(order, monkeypatch):
    client, seen = order
    monkeypatch.setattr(sideeffects, "_run_after_commit", lambda session, ids: seen.append(f"ran {ids}"))

    @client.app.post("/t/effect")
    def effect(db: Session = Depends(get_db)):
        db.info[sideeffects._PENDING] = ["se_1"]
        return {"ok": True}

    assert client.post("/t/effect").status_code == 200
    assert seen.index("commit") < seen.index("answer 200") < seen.index("ran ['se_1']")
