"""Postgres races for Second Opinion and Who Has This Data: one claimer, one weekly slot, one decision."""
from __future__ import annotations

import os
import threading
import time

import pytest

from agora.core import db as core_db
from agora.core import groups as cg
from agora.modules.datafinder import cards, search
from agora.modules.datafinder import service as finder
from agora.modules.datafinder.models import DataRequest
from agora.modules.secondopinion import api, privacy
from agora.modules.secondopinion.models import Candidate, Escalation
from tests.secondopinion.test_ladder import Q, _expert

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")


def _race(*works) -> list:
    barrier, out, lock = threading.Barrier(len(works)), [], threading.Lock()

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

    threads = [threading.Thread(target=run, args=(w,)) for w in works]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def _ok(results: list) -> int:
    return sum(1 for r in results if not isinstance(r, Exception))


@pytest.mark.parametrize("attempt", range(3))
def test_two_experts_claiming_at_once_one_wins(db, make_user, attempt):
    alice = make_user("Alice")
    experts = [make_user(f"Ex{i}") for i in range(4)]
    for ex in experts:
        _expert(db, ex)
    eid = api.escalate(db, alice.id, Q, "other", None)["id"]
    db.commit()
    ids = [e.id for e in experts]
    results = _race(*[lambda s, u=u: api.claim(s, eid, u, agree_confidentiality=True)["id"] for u in ids])
    assert _ok(results) == 1, results
    db.expire_all()
    assert db.query(Candidate).filter_by(escalation_id=eid, status="claimed").count() == 1


def test_one_expert_cannot_beat_the_weekly_cap_by_claiming_two_at_once(db, make_user):
    alice, ex = make_user("Alice"), make_user("Ex")
    _expert(db, ex, weekly_cap=1)
    ids = [api.escalate(db, alice.id, Q, "other", None)["id"] for _ in range(2)]
    db.commit()
    uid = ex.id
    results = _race(*[lambda s, e=e: api.claim(s, e, uid, agree_confidentiality=True)["id"] for e in ids])
    assert _ok(results) == 1, results


def test_claim_against_cancel_never_leaves_a_claim_on_a_cancelled_question(db, make_user):
    from agora.modules.secondopinion import service

    alice, ex = make_user("Alice"), make_user("Ex")
    _expert(db, ex)
    eid = api.escalate(db, alice.id, Q, "other", None)["id"]
    db.commit()
    a, u = alice.id, ex.id
    _race(lambda s: service.cancel(s, eid, a).state, lambda s: api.claim(s, eid, u, True)["state"])
    db.expire_all()
    assert db.get(Escalation, eid).state == "cancelled"


def test_two_members_deciding_at_once_open_one_conversation(db, make_user):
    holder, second, searcher = make_user("h"), make_user("h2"), make_user("s")
    g = cg.create_group(db, "Fish Lab", holder.id)
    cg.add_member(db, g.id, second.id, role="admin")
    cards.add_card(db, g.id, holder.id, "single-cell RNA-seq", "zebrafish", "large", [], "open")
    ref = search.search(db, searcher.id, "zebrafish single-cell RNA-seq")["datasets"][0]["ref"]
    rid = finder.request(db, ref, searcher.id, "hello")["id"]
    db.commit()
    ids = [holder.id, second.id]
    results = _race(*[lambda s, u=u: finder.decide(s, rid, u, True)["id"] for u in ids])
    assert _ok(results) == 1, results
    db.expire_all()
    assert db.get(DataRequest, rid).status == "revealed"


def test_double_tap_on_send_request_makes_one_request(db, make_user):
    holder, searcher = make_user("h"), make_user("s")
    g = cg.create_group(db, "Fish Lab", holder.id)
    cards.add_card(db, g.id, holder.id, "single-cell RNA-seq", "zebrafish", "large", [], "open")
    ref = search.search(db, searcher.id, "zebrafish single-cell RNA-seq")["datasets"][0]["ref"]
    db.commit()
    uid = searcher.id
    results = _race(*[lambda s: finder.request(s, ref, uid, "hello")["id"]] * 3)
    assert _ok(results) == 1, results


def test_listing_my_questions_and_the_job_never_deadlock(db, make_user, monkeypatch):
    """Both used to lock several overdue questions, in opposite orders."""
    from datetime import timedelta

    from agora.core.auth import Principal
    from agora.core.ids import utcnow
    from agora.modules.secondopinion import router, service

    alice, now = make_user("Alice"), utcnow()
    for i in range(6):
        e = Escalation(requester_id=alice.id, question=Q, state="experts", step_deadline=now - timedelta(minutes=1))
        e.created_at = now - timedelta(hours=6 - i)
        db.add(e)
    db.commit()
    real = service.lock

    def slow(s, eid):
        out = real(s, eid)
        time.sleep(0.05)
        return out

    monkeypatch.setattr(service, "lock", slow)
    me = Principal(user_id=alice.id, roles=set(), is_agent=False)
    results = _race(service.advance_due, lambda s: router.mine(50, 0, me, s), lambda s: router.inbox(50, 0, me, s),
                    lambda s: privacy.withdraw_user(s, alice.id), service.advance_due)
    assert _ok(results) == 5, results
    db.expire_all()
    assert db.query(Escalation).filter(Escalation.state.in_(service.OPEN_STATES)).count() == 0
