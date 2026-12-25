"""Postgres races: one desk per paper, one answer per question, one 60-second read, no more readers than asked for."""
from __future__ import annotations

import os
import threading
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from agora.core import db as core_db
from agora.core.ids import utcnow
from agora.modules.coldread import reading, service
from agora.modules.coldread.models import CRAssignment, CRReading, CRSubmission
from agora.modules.coldread.readers import match_readers
from agora.modules.frontdesk import queue
from agora.modules.frontdesk import service as desks
from agora.modules.frontdesk.models import Desk, DeskQuestion

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
N = 6
ANS = {"about": "protein folding", "found": "slower", "matters": "cells", "confused": "nothing"}


def _race(work) -> list:
    barrier, out, lock = threading.Barrier(N), [], threading.Lock()

    def run(i: int) -> None:
        s = core_db.session_factory()()
        try:
            barrier.wait()
            res = work(s, i)
            s.commit()
        except HTTPException as exc:
            s.rollback()
            res = exc.status_code
        except Exception as exc:  # noqa: BLE001 - collected and asserted on
            s.rollback()
            res = exc
        finally:
            s.close()
        with lock:
            out.append(res)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(N)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def test_one_desk_per_paper(db, make_user, monkeypatch):
    from agora.modules.integrations import api as integ
    monkeypatch.setattr(integ, "resolve_paper", lambda i: {"title": "T", "doi": "10.1/x", "authors": []})
    monkeypatch.setattr(integ, "works_for", lambda db, uid: [])
    ids = [make_user(f"U{i}").id for i in range(N)]
    out = _race(lambda s, i: desks.create_desk(s, ids[i], "10.1/x").id)
    assert out.count(409) == N - 1, out
    assert db.scalar(select(func.count()).select_from(Desk)) == 1


def test_one_answer_wins(db, make_user):
    u = make_user("Owner")
    d = Desk(paper_key="doi:1", slug="s", title="T", owner_id=u.id, verified=True)
    db.add(d)
    db.flush()
    q = DeskQuestion(desk_id=d.id, text="Why?")
    db.add(q)
    db.commit()
    out = _race(lambda s, i: queue.author_answer(s, s.get(Desk, d.id), q.id, u.id, f"Answer {i}")["answer"])
    db.expire_all()
    won = [r for r in out if isinstance(r, str)]
    assert out.count(409) == N - 1 and won == [db.get(DeskQuestion, q.id).answer], out


def test_a_read_opens_and_is_answered_once(db, make_user):
    author, reader = make_user("Author"), make_user("Reader")
    sub = CRSubmission(author_id=author.id, abstract="x" * 200, abstract_hash="h", readers_wanted=3)
    db.add(sub)
    db.flush()
    a = CRAssignment(submission_id=sub.id, author_id=author.id, reader_id=reader.id)
    db.add(a)
    db.commit()
    out = _race(lambda s, i: reading.open_read(s, a.id, reader.id, True)["text"][:1])
    assert out.count("x") == 1 and out.count(409) == N - 1, out
    later = utcnow() + timedelta(seconds=90)
    out = _race(lambda s, i: reading.answer(s, a.id, reader.id, ANS, now=later)["ok"])
    assert out.count(True) == 1 and out.count(409) == N - 1, out
    assert db.scalar(select(func.count()).select_from(CRReading)) == 1


def test_never_more_readers_than_asked_for(db, make_user):
    author = make_user("Author")
    for i in range(12):
        service.volunteer(db, make_user(f"R{i}").id)
    sub = CRSubmission(author_id=author.id, abstract="x" * 200, abstract_hash="h", readers_wanted=3)
    db.add(sub)
    db.commit()
    out = _race(lambda s, i: match_readers(s, sub.id))
    assert sorted(out) == [0] * (N - 1) + [3], out


def test_first_volunteering_twice_at_once(db, make_user):
    u = make_user("Keen")
    out = _race(lambda s, i: service.volunteer(s, u.id)["active"])
    assert out == [True] * N, out
