"""Postgres: two people act at the same moment on a pilot, an abstract or a desk, and neither act is lost."""
from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from agora.core import groups
from agora.core.db import session_factory
from agora.core.ids import utcnow
from agora.modules.coldread import ai, reading
from agora.modules.coldread import service as cold
from agora.modules.coldread.models import CRAssignment, CRReading, CRSubmission
from agora.modules.frontdesk import asking
from agora.modules.frontdesk import service as desks
from agora.modules.frontdesk.models import Desk, DeskQuestion
from agora.modules.pilotmatch import service as pilots
from agora.modules.pilotmatch.models import PMInvite, PMPilot
from tests.coldread.test_coldread import ABS, ANS

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")


def _start(work: Callable) -> tuple[threading.Thread, dict[str, Any]]:
    out: dict[str, Any] = {}

    def run() -> None:
        s = session_factory()()
        try:
            out["result"] = work(s)
            s.commit()
        except Exception as exc:  # noqa: BLE001 - collected and asserted on
            s.rollback()
            out["error"] = exc
        finally:
            s.close()

    t = threading.Thread(target=run)
    t.start()
    return t, out


def _overlap(first: Callable, second: Callable) -> tuple[Any, dict[str, Any], bool]:
    """`first` runs and commits only after `second` has started. (result, outcome of second, did second wait)"""
    s = session_factory()()
    try:
        res = first(s)
        t, out = _start(second)
        time.sleep(1)
        waited = t.is_alive()
        s.commit()
    finally:
        s.close()
    t.join(20)
    assert not t.is_alive()
    return res, out, waited


@pytest.fixture
def pilot(db, make_user):
    m, a = make_user("Maker"), make_user("Admin")
    g = groups.create_group(db, "Lab", a.id)
    p = PMPilot(maker_id=m.id, title="T", tool_description="d", status="open")
    db.add(p)
    db.flush()
    i = PMInvite(pilot_id=p.id, group_id=g.id)
    db.add(i)
    db.commit()
    return m.id, a.id, p.id, i.id


def _close(s, p, m):
    return pilots.close_pilot(s, pilots.own_pilot(s, p, m, lock=True)).status


def test_closing_a_pilot_keeps_an_agreement_made_meanwhile(db, pilot):
    m, a, p, i = pilot
    _, out, waited = _overlap(lambda s: pilots.accept(s, a, i, True).status, lambda s: _close(s, p, m))
    db.expire_all()
    inv = db.get(PMInvite, i)
    assert waited and "error" not in out
    assert (inv.status, inv.accepted_by, bool(inv.agreement), db.get(PMPilot, p).status) == ("accepted", a, True, "closed")


def test_accepting_a_pilot_closed_meanwhile_is_refused(db, pilot):
    m, a, p, i = pilot
    _, out, _ = _overlap(lambda s: _close(s, p, m), lambda s: pilots.accept(s, a, i, True).status)
    db.expire_all()
    assert isinstance(out.get("error"), HTTPException), out
    assert db.get(PMInvite, i).status == "expired" and not db.get(PMInvite, i).agreement


@pytest.fixture
def opened(db, make_user):
    a, r = make_user("Author"), make_user("Reader")
    cold.volunteer(db, r.id)
    s = cold.submit(db, a.id, ABS, "T")
    x = db.scalars(select(CRAssignment)).one()
    reading.open_read(db, x.id, r.id, True)
    db.commit()
    return a.id, r.id, s["id"], x.id


def _answer(s, x, r):
    return reading.answer(s, x, r, ANS, now=utcnow() + timedelta(seconds=90))


@pytest.mark.parametrize("answer_first", [True, False])
def test_no_answer_outlives_a_deleted_abstract(db, opened, answer_first):
    a, r, sid, x = opened
    work = [lambda s: _answer(s, x, r), lambda s: cold.delete_submission(s, sid, a)]
    _, out, waited = _overlap(*(work if answer_first else reversed(work)))
    assert waited and ("error" in out) != answer_first
    db.expire_all()
    assert db.get(CRSubmission, sid) is None and not list(db.scalars(select(CRReading)))


@pytest.mark.parametrize("close_first", [True, False])
def test_declining_while_the_author_closes_never_deadlocks(db, opened, close_first):
    a, r, sid, x = opened
    work = [lambda s: cold.close(s, sid, a), lambda s: reading.decline(s, x, r)]
    _, out, _ = _overlap(*(work if close_first else reversed(work)))
    assert "deadlock" not in str(out.get("error", "")).lower()
    db.expire_all()
    assert db.get(CRSubmission, sid).status == "closed"


def test_a_daily_limit_holds_for_two_opens_at_once(db, make_user, monkeypatch):
    monkeypatch.setattr(reading, "MAX_OPENS_PER_DAY", 1)
    r = make_user("Reader")
    cold.volunteer(db, r.id)
    for n in range(2):
        s = CRSubmission(author_id=make_user(f"A{n}").id, title="T", abstract=ABS, abstract_hash="h")
        db.add(s)
        db.flush()
        db.add(CRAssignment(submission_id=s.id, author_id=s.author_id, reader_id=r.id))
    db.commit()
    one, two = db.scalars(select(CRAssignment.id))
    _, out, waited = _overlap(lambda s: reading.open_read(s, one, r.id, True), lambda s: reading.open_read(s, two, r.id, True))
    assert waited and isinstance(out.get("error"), HTTPException), out


def test_two_ai_readers_at_most(db, opened, monkeypatch):
    a, _r, sid, _x = opened
    db.add(CRReading(submission_id=sid, ai=True, understood=ANS))
    db.commit()
    monkeypatch.setattr(ai, "opted_in", lambda *_: True)
    monkeypatch.setattr(ai, "_ask", lambda *_a, **_k: '{"about": "a", "found": "b", "matters": "c", "confused": "d"}')
    _, out, waited = _overlap(lambda s: ai.add_ai_reader(s, sid, a), lambda s: ai.add_ai_reader(s, sid, a))
    assert waited and isinstance(out.get("error"), HTTPException), out


@pytest.mark.parametrize("ask_first", [True, False])
def test_a_question_never_outlives_its_desk(db, make_user, ask_first):
    u = make_user("Owner")
    d = Desk(paper_key="doi:1", slug="s", title="T", owner_id=u.id, verified=True)
    db.add(d)
    db.commit()
    did = d.id
    work = [lambda s: asking.submit(s, s.get(Desk, did), "Why this?", None, "1.2.3.4"),
            lambda s: desks.close_desk(s, desks.manage(s, did, u.id, owner_only=True))]
    _overlap(*(work if ask_first else reversed(work)))
    db.expire_all()
    assert db.get(Desk, did) is None and not list(db.scalars(select(DeskQuestion)))
