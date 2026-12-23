"""Postgres races for the waitlist budget: several workers never send more than the budget, nor one address twice."""
from __future__ import annotations

import os
import threading
from datetime import UTC, datetime, timedelta

import pytest

from agora.core import db as core_db
from agora.jobs import JOB_SESSION_KEY, JobContext
from agora.modules.waitlist import jobs, mailer, sending, service, wording
from agora.modules.waitlist.config import waitlist_settings

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
NOW = datetime(2026, 12, 23, 12, 10, tzinfo=UTC)
N = 6


def _race(work) -> list:
    barrier, out, lock = threading.Barrier(N), [], threading.Lock()

    def run() -> None:
        s = core_db.session_factory()()
        try:
            barrier.wait()
            res = work(s)
            s.commit()
        except Exception as exc:  # noqa: BLE001 - collected and asserted on
            s.rollback()
            res = exc
        finally:
            s.close()
        with lock:
            out.append(res)

    threads = [threading.Thread(target=run) for _ in range(N)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


@pytest.fixture
def budget(monkeypatch):
    monkeypatch.setenv("AGORA_WAITLIST_OPEN", "1")
    monkeypatch.setenv("AGORA_WAITLIST_CONFIRMATIONS_PER_DAY", "10")
    monkeypatch.setenv("AGORA_WAITLIST_CONFIRMATIONS_PER_HOUR", "7")


def test_the_last_units_are_taken_once(db, budget):
    def take(s):
        got = 0
        for _ in range(5):
            got += sending.reserve(s, NOW, waitlist_settings())
            s.commit()
        return got

    out = _race(take)
    assert all(isinstance(x, int) for x in out), out
    assert sum(out) == 7
    st = sending.state(db, NOW)
    assert st["sent_this_hour"] == 7 and st["sent_today"] == 7  # a refused unit was given back to the day


def test_workers_together_stay_inside_the_budget(db, budget):
    for i in range(20):
        service.join(db, f"p{i}@example.org", "mathematics", None, True, wording.CURRENT_CONSENT, now=NOW)
    db.commit()
    fake = mailer.FakeSender()
    mailer.set_sender(fake)
    try:
        def work(s):
            s.info[JOB_SESSION_KEY] = JobContext("waitlist.send_confirmations")  # real commits, as in the worker
            return jobs.send_due_confirmations(s, now=NOW + timedelta(minutes=1))

        out = _race(work)
        assert all(isinstance(x, dict) for x in out), out
        assert sum(x["sent"] for x in out) == len(fake.sent) == 7
        assert len({m.to for m in fake.sent}) == 7
        out = _race(lambda s: (s.info.update({JOB_SESSION_KEY: JobContext("j")}),
                               jobs.send_due_confirmations(s, now=NOW + timedelta(hours=1)))[1])
        assert len(fake.sent) == 10 and len({m.to for m in fake.sent}) == 10, out
    finally:
        mailer.set_sender(None)
