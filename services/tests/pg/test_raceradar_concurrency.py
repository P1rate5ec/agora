"""Postgres races for Race Radar: two answers at once, and two admins adding drafts past the daily cap."""
from __future__ import annotations

import os
import threading
from datetime import timedelta

import pytest

from agora.core import db as core_db
from agora.core import groups as cg
from agora.core.ids import utcnow
from agora.modules.raceradar import api, overlaps, service
from agora.modules.raceradar import client as rc
from agora.modules.raceradar.models import RadarFingerprint, RadarOverlap
from tests.raceradar.test_raceradar import DRAFT, SAME_IDEA

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")


def _race(jobs) -> list:
    barrier, out, lock = threading.Barrier(len(jobs)), [], threading.Lock()

    def run(work) -> None:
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

    threads = [threading.Thread(target=run, args=(j,)) for j in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def _fp(text):
    f = rc.fingerprint(text)
    return f["keyword_hashes"], f["phrase_hashes"]


def test_both_groups_agreeing_at_once_reveals(db, make_user):
    a, b = make_user("a"), make_user("b")
    ga, gb = cg.create_group(db, "A", a.id).id, cg.create_group(db, "B", b.id).id
    for user, gid, text in ((a, ga, DRAFT), (b, gb, SAME_IDEA)):
        service.register(db, gid, user.id, *_fp(text), ["cs.LG"], blind=True)
    db.commit()
    api.run_overlap_check(db, utcnow() + timedelta(days=3))
    db.commit()
    oid = db.query(RadarOverlap).one().id
    out = _race([lambda s: overlaps.consent(s, oid, ga, a.id, True),
                 lambda s: overlaps.consent(s, oid, gb, b.id, True)])
    assert all(isinstance(x, dict) for x in out), out
    db.expire_all()
    ov = db.get(RadarOverlap, oid)
    assert (ov.status, ov.consent_a, ov.consent_b) == ("revealed", True, True)


def test_drafts_added_at_once_stay_inside_the_cap(db, make_user):
    admins = [make_user(f"u{i}") for i in range(8)]
    gid = cg.create_group(db, "A", admins[0].id).id
    for u in admins[1:]:
        cg.add_member(db, gid, u.id, role="admin")
    db.commit()
    words, pairs = _fp(DRAFT)
    out = _race([lambda s, u=u.id: service.register(s, gid, u, words, pairs, ["cs.LG"]) for u in admins])
    assert sum(isinstance(x, dict) for x in out) == service.SUBMISSIONS_PER_DAY, out
    assert db.query(RadarFingerprint).count() == service.SUBMISSIONS_PER_DAY
