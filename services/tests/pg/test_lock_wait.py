"""A request that waits for somebody else's row lock gives up with a plain 503; the app never hangs (Postgres)."""
from __future__ import annotations

import os
import threading

import pytest
from sqlalchemy import select, text

from agora.core import db as core_db
from agora.core.models import User
from agora.modules.travelinganalysis import common
from agora.modules.travelinganalysis.models import AnalysisPackage

URL = os.environ.get("AGORA_TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL.startswith("postgresql"), reason="needs Postgres")


@pytest.fixture
def app_engine(monkeypatch):
    """The engine as the app builds it (get_engine), with a wait of one second."""
    monkeypatch.setenv("AGORA_DB_LOCK_TIMEOUT", "1")
    plain = URL.split("?")[0]
    engine = core_db.make_engine(plain, core_db.lock_wait_options(plain))
    before = core_db.get_engine()
    core_db.set_engine(engine)
    yield engine
    core_db.set_engine(before)
    engine.dispose()


def _locking_app():
    from fastapi import Depends

    from agora.main import create_app

    app = create_app()

    @app.post("/lock-wait-test/{first}/{second}")
    def _change(first: str, second: str, db=Depends(core_db.get_db)):
        for uid in (first, second):
            db.execute(select(User.id).where(User.id == uid).with_for_update())
            if app.state.gate and uid == first:
                app.state.gate.wait(10)  # both hold their first row before either asks for the second
        return {"ok": True}

    app.state.gate = None
    return app


def test_waiting_for_a_held_row_ends_in_a_plain_503(make_user, app_engine):
    from fastapi.testclient import TestClient

    u = make_user()
    with TestClient(_locking_app()) as c, core_db.session_factory()() as holder:
        holder.execute(select(User.id).where(User.id == u.id).with_for_update())
        r = c.post(f"/lock-wait-test/{u.id}/{u.id}")
        assert r.status_code == 503 and r.headers["Retry-After"] and "lock" not in r.text.lower()
        holder.rollback()
        assert c.post(f"/lock-wait-test/{u.id}/{u.id}").status_code == 200  # the connection is usable again


def test_a_deadlock_costs_one_side_a_503_not_a_crash(make_user, app_engine, monkeypatch):
    from fastapi.testclient import TestClient

    a, b = make_user(), make_user()
    app = _locking_app()
    app.state.gate = threading.Barrier(2)
    with app_engine.connect() as c:  # let the deadlock check (after one second by default) win from the wait limit
        c.execute(text(f'ALTER DATABASE "{app_engine.url.database}" SET deadlock_timeout = \'100ms\''))
        c.commit()
    app_engine.dispose()
    try:
        with TestClient(app) as c:
            out: list[int] = []

            def go(x: str, y: str) -> None:
                out.append(c.post(f"/lock-wait-test/{x}/{y}").status_code)

            threads = [threading.Thread(target=go, args=p) for p in ((a.id, b.id), (b.id, a.id))]
            for t in threads:
                t.start()
            for t in threads:
                t.join(30)
    finally:
        with app_engine.connect() as c:
            c.execute(text(f'ALTER DATABASE "{app_engine.url.database}" RESET deadlock_timeout'))
            c.commit()
    assert sorted(out) == [200, 503]


def test_the_clean_up_of_a_deleted_account_waits_longer(db, app_engine):
    s = core_db.session_factory()()
    assert s.scalar(text("SHOW lock_timeout")) == "1s"
    with pytest.raises(common.NotFound):
        common.lock(s, "nothing", wait=True)
    assert s.scalar(text("SHOW lock_timeout")) == "0"
    s.rollback()
    assert s.scalar(text("SHOW lock_timeout")) == "1s" and s.query(AnalysisPackage).count() == 0
    s.close()


def test_the_limit_is_for_the_app_only(monkeypatch):
    monkeypatch.delenv("AGORA_DB_LOCK_TIMEOUT", raising=False)
    assert core_db.lock_wait_options("postgresql+psycopg://h/d") == {"options": "-c lock_timeout=30s"}
    assert core_db.lock_wait_options("postgresql+psycopg://h/d?options=-c%20x%3D1") == {}
    assert core_db.lock_wait_options("sqlite://") == {}
    monkeypatch.setenv("AGORA_DB_LOCK_TIMEOUT", "0")
    assert core_db.lock_wait_options("postgresql+psycopg://h/d") == {}
