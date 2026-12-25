"""Postgres races for Paper Rooms and Two-Way References: double taps and two people at the same moment."""
from __future__ import annotations

import os
import threading
from datetime import UTC, datetime, timedelta

import pytest

from agora.core import db as core_db
from agora.core import groups
from agora.core.ids import utcnow
from agora.modules.labrefs import asking, service
from agora.modules.labrefs.models import Affiliation, Inquiry, Invite, Lab, Thread
from agora.modules.paperrooms import clubs, resolver, sessions
from agora.modules.paperrooms import service as rooms
from agora.modules.paperrooms.models import ClubSession, ClubVote, PaperRoom
from agora.modules.paperrooms.scheduler import schedule_due_sessions

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
N = 6


def _race(work) -> list:
    barrier, out, lock = threading.Barrier(N), [], threading.Lock()

    def run(i: int) -> None:
        s = core_db.session_factory()()
        try:
            barrier.wait()
            res = work(s, i)
            s.commit()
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


def _ok(out: list) -> int:
    return sum(not isinstance(r, Exception) for r in out)


@pytest.fixture(autouse=True)
def _offline(monkeypatch, chat):
    monkeypatch.setenv("AGORA_FLAG_LABREFS", "1")
    resolver.set_resolver(resolver.FakePaperResolver())


def test_a_double_tap_opens_one_room(db, make_user):
    uid = make_user().id
    out = _race(lambda s, i: rooms.room_for_paper_obj(s, "10.1234/x", uid)[0].id)
    assert db.query(PaperRoom).count() == 1, out
    assert _ok(out) == N


def _club(db, make_user, **more):
    users = [make_user() for _ in range(N)]
    g = groups.create_group(db, "Club", users[0].id, member_ids=[u.id for u in users[1:]])
    club = clubs.create_club(db, users[0].id, g.id, "Weekly club", **more)
    db.commit()
    return [u.id for u in users], club.id


def test_two_workers_and_votes(db, make_user):
    ids, cid = _club(db, make_user, auto_schedule=True)
    paper = clubs.queue_paper(db, cid, ids[0], "10.1234/a").id
    db.commit()
    now = datetime(2026, 6, 1, 6, 0, tzinfo=UTC)
    out = _race(lambda s, i: schedule_due_sessions(s, now))
    assert db.query(ClubSession).count() == 1, out
    cid2 = clubs.queue_paper(db, cid, ids[0], "10.1234/b").id
    db.commit()
    assert paper != cid2
    out = _race(lambda s, i: clubs.vote(s, cid2, ids[1 + i % 2]))
    assert _ok(out) == N and db.query(ClubVote).filter_by(paper_id=cid2).count() == 2, out


def test_an_organiser_double_tap_sets_one_meeting(db, make_user):
    ids, cid = _club(db, make_user)
    start = utcnow().replace(minute=0, second=0, microsecond=0) + timedelta(days=2)
    out = _race(lambda s, i: sessions.set_meeting(s, cid, ids[0], start).id)
    assert db.query(ClubSession).count() == 1 and _ok(out) == 1, out


def test_references_races(db, make_user):
    old = utcnow() - timedelta(days=60)
    asker, others = make_user(created_at=old), [make_user(created_at=old, orcid=f"0000-0000-0000-{i:04d}") for i in range(N)]
    aid = asker.id
    uids = [u.id for u in others]
    from tests.labrefs.lab import iD

    out = _race(lambda s, i: service.create_lab(s, uids[i], f"Lab {i}", iD(1), "").id)
    assert db.query(Lab).count() == 1 and len(set(out)) == 1, out
    lab = db.query(Lab).one()
    for n, u in enumerate(others):
        u.orcid = iD(100 + n)
        db.add(Affiliation(lab_id=lab.id, user_id=u.id, evidence="coauthorship", verified_at=utcnow()))
    lab.pool_open, lab.pool_checked_at, lid = True, utcnow(), lab.id
    db.commit()
    out = _race(lambda s, i: asking.open_inquiry(s, aid, lid, True).id)
    assert db.query(Inquiry).count() == 1 and _ok(out) == 1 and db.query(Invite).count() == N, out
    inv = db.query(Invite).first()
    iid, mid = inv.id, inv.member_id
    out = _race(lambda s, i: asking.respond_invite(s, mid, iid, True, True))
    db.expire_all()
    assert _ok(out) == 1 and db.query(Thread).count() == 1 and db.get(Invite, iid).status == "accepted", out
