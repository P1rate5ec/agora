"""Saving before the answer: once per request, for every kind of route, and with streams and background work intact."""
from __future__ import annotations

import pytest
from fastapi import BackgroundTasks, Depends, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session

from agora.core import events, sideeffects
from agora.core.db import get_db, get_engine
from agora.core.models import User
from agora.core.saving import _saving
from agora.main import create_app


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
def web(app):
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def writes(db):
    """Names of members written to the database, once per INSERT that reached it."""
    seen: list[str] = []

    def saw(_mapper, _conn, user: User) -> None:
        seen.append(user.display_name)

    event.listen(User, "after_insert", saw)
    yield seen
    event.remove(User, "after_insert", saw)


def _names(db: Session) -> list[str]:
    db.expire_all()
    return sorted(u.display_name for u in db.query(User))


def _add(db: Session, name: str) -> None:
    db.add(User(display_name=name))
    db.flush()


def test_every_route_saves_exactly_once(app):
    """No route is left out and none carries the dependency twice."""
    def count(dependant) -> int:
        return (dependant.call is _saving) + sum(count(d) for d in dependant.dependencies)

    counts = {}
    for ctx in iter_route_contexts(app.routes):
        dependant = getattr(ctx, "dependant", None)
        if dependant is not None and getattr(ctx, "path", ""):
            counts[f"{sorted(ctx.methods or ())} {ctx.path}"] = count(dependant)
    assert len(counts) > 1000
    assert {k: n for k, n in counts.items() if n != 1} == {}


def test_a_change_is_written_once(app, web, db, writes):
    @app.post("/t/once")
    def once(db: Session = Depends(get_db)):
        _add(db, "Once")
        return {"ok": True}

    assert web.post("/t/once").status_code == 200
    assert writes == ["Once"] and _names(db) == ["Once"]


def test_an_async_route_saves_first_too(app, web, db):
    seen_by_answer: list[list[str]] = []

    @app.post("/t/async")
    async def endpoint(db: Session = Depends(get_db)):
        _add(db, "Async")
        return {"ok": True}

    async def watch(scope, receive, send):
        async def noted(message):
            if message["type"] == "http.response.start":
                with Session(get_engine()) as other:
                    seen_by_answer.append(_names(other))
            await send(message)
        await app(scope, receive, noted)

    assert TestClient(watch).post("/t/async").status_code == 200
    assert seen_by_answer == [["Async"]]


def test_a_stream_starts_after_the_save_and_can_still_use_its_session(app, web, db):
    @app.post("/t/stream")
    def stream(db: Session = Depends(get_db)):
        _add(db, "Before")

        def chunks():
            with Session(get_engine()) as other:
                yield ",".join(_names(other))
            _add(db, "During")
            yield "|" + ",".join(sorted(u.display_name for u in db.query(User)))

        return StreamingResponse(chunks())

    assert web.post("/t/stream").text == "Before|Before,During"
    assert _names(db) == ["Before", "During"]


def test_a_stream_that_breaks_keeps_what_was_saved_and_drops_the_rest(app, web, db):
    @app.post("/t/broken-stream")
    def stream(db: Session = Depends(get_db)):
        _add(db, "Kept")

        def chunks():
            yield "a"
            _add(db, "Dropped")
            raise RuntimeError("the reader went away")

        return StreamingResponse(chunks())

    try:
        web.post("/t/broken-stream")
    except RuntimeError:
        pass
    assert _names(db) == ["Kept"]


def test_background_work_sees_the_save_and_is_saved_itself(app, web, db, writes):
    @app.post("/t/background")
    def background(later: BackgroundTasks, db: Session = Depends(get_db)):
        _add(db, "Now")

        def work() -> None:
            with Session(get_engine()) as other:
                assert _names(other) == ["Now"]
            _add(db, "Later")

        later.add_task(work)
        return {"ok": True}

    assert web.post("/t/background").status_code == 200
    assert _names(db) == ["Later", "Now"] and writes == ["Now", "Later"]


@pytest.mark.parametrize("fault", [HTTPException(409, "no"), RuntimeError("boom")])
def test_an_error_after_a_flush_saves_nothing_and_calls_nothing(app, web, db, monkeypatch, fault):
    ran: list[object] = []
    monkeypatch.setattr(sideeffects, "_run_after_commit", lambda _s, ids: ran.append(ids))
    monkeypatch.setattr(events, "_relay_after_commit", lambda _s, ids: ran.append(ids))

    @app.post("/t/error")
    def error(db: Session = Depends(get_db)):
        _add(db, "Nobody")
        sideeffects.enqueue(db, "test.none", {})
        db.info[events._PENDING] = ["ev_1"]
        raise fault

    assert web.post("/t/error").status_code in (409, 500)
    assert _names(db) == [] and ran == []


def test_an_answer_that_cannot_be_built_saves_nothing(app, web, db):
    @app.post("/t/bad-answer", response_model=dict[str, int])
    def bad(db: Session = Depends(get_db)):
        _add(db, "Nobody")
        return {"n": "not a number"}

    assert web.post("/t/bad-answer").status_code == 500
    assert _names(db) == []


def test_event_delivery_waits_for_the_answer_and_happens_once(app, web, db, monkeypatch):
    order: list[object] = []
    monkeypatch.setattr(events, "_relay_after_commit", lambda _s, ids: order.append(tuple(ids)))

    @app.post("/t/event")
    def publish(db: Session = Depends(get_db)):
        db.info[events._PENDING] = ["ev_1"]
        return JSONResponse({"ok": True}, background=None)

    async def watch(scope, receive, send):
        async def noted(message):
            if message["type"] == "http.response.start":
                order.append("answer")
            await send(message)
        await app(scope, receive, noted)

    assert TestClient(watch).post("/t/event").status_code == 200
    assert order == ["answer", ("ev_1",)]


def test_a_route_that_needs_no_database_works_without_one(app, web, monkeypatch):
    def down(*_a, **_k):
        raise AssertionError("the health check opened a database connection")

    monkeypatch.setattr(get_engine().dialect, "do_begin", down)
    event.listen(get_engine(), "checkout", down)
    try:
        assert web.get("/healthz").status_code == 200
    finally:
        event.remove(get_engine(), "checkout", down)
