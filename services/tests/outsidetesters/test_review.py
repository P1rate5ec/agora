"""Regression tests of the live walk and second review."""
import os
from datetime import timedelta

import pytest
from fastapi import HTTPException

from agora.core import db as core_db
from agora.core.groups import create_group
from agora.core.ids import utcnow
from agora.core.models import GroupMember
from agora.modules.neutralground import provider as ground
from agora.modules.outsidetesters import api, lifecycle, sessions
from agora.modules.outsidetesters.models import Enrollment
from tests.outsidetesters.test_flow import SALT, WATER, _on, real_ground, w  # noqa: F401 - fixtures


def test_own_name_is_shown(w):  # noqa: F811
    pid = w.programme()
    assert w.get(w.arb, f"/programmes/{pid}")["arbiter_name"] == "Arbiter"


def test_characters_the_database_cannot_store(w):  # noqa: F811
    real_ground(b"20\x00 g/mol")  # what a program writes is not under Agora's control
    pid = w.ready()
    w.target(pid)
    sid = w.post(w.t1, f"/programmes/{pid}/sessions")["id"]
    out = w.post(w.t1, f"/programmes/{pid}/sessions/{sid}/ask", {"question": "Mass\x00 of water?"})
    assert out["answer"] == "20 g/mol"
    ev = {"probe_id": out["probe_id"], "question": "Mass\x00 of water?", "answer": out["answer"]}
    f = w.find(pid, w.t1, title="Wrong\x00 mass", evidence=[ev])
    assert f["title"] == "Wrong mass" and f["evidence"][0]["question"] == "Mass of water?"
    done = w.triage(pid, f["id"], decision="reject", note="N\x00o")
    assert done["triage_note"] == "No"
    assert w.get(w.t2, "/programmes?q=%00")["items"]


def test_a_room_that_cannot_run_says_so_and_counts_nothing(w, monkeypatch):  # noqa: F811
    p = real_ground()
    pid = w.ready()
    w.target(pid)
    sid = w.post(w.t1, f"/programmes/{pid}/sessions")["id"]
    monkeypatch.setattr(p, "provision", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("docker CLI not found")))
    r = w.post(w.t1, f"/programmes/{pid}/sessions/{sid}/ask", {"question": "x"}, 503)
    assert "docker" not in r["detail"]
    assert w.get(w.t1, f"/programmes/{pid}")["session"]["questions"] == 0
    ground.set_provider(None)


def test_an_arbiter_who_joined_the_owner_side_cannot_decide(w, db):  # noqa: F811
    pid = w.ready()
    fid = w.find(pid, w.t1)["id"]
    w.triage(pid, fid, decision="reject", note="No")
    w.post(w.t1, f"/programmes/{pid}/findings/{fid}/dispute", {"statement": "Yes"})
    create_group(db, "New friends", w.owner.id, member_ids=[w.arb.id])
    db.commit()
    r = w.post(w.arb, f"/programmes/{pid}/findings/{fid}/arbitrate", {"accept": False, "note": "No"}, 409)
    assert "step down" in r["detail"]
    w.post(w.arb, f"/programmes/{pid}/arbiter/resign")


def test_a_tester_cannot_become_the_arbiter(w):  # noqa: F811
    pid = w.ready()
    w.find(pid, w.t2, SALT)
    w.post(w.arb, f"/programmes/{pid}/arbiter/resign")
    w.post(w.owner, f"/programmes/{pid}/arbiter", {"arbiter_id": w.t1.id}, 400)
    w.post(w.t2, f"/programmes/{pid}/leave")
    w.post(w.owner, f"/programmes/{pid}/arbiter", {"arbiter_id": w.t2.id}, 400)  # sent in findings


def test_nobody_answers_their_own_finding(w, db):  # noqa: F811
    pid = w.ready()
    fid = w.find(pid, w.t1, WATER)["id"]
    db.add(GroupMember(group_id=w.gid, user_id=w.t1.id, role="admin"))
    db.commit()
    w.post(w.t1, f"/programmes/{pid}/findings/{fid}/triage", {"decision": "accept"}, 403)
    assert "triage" not in next(f for f in w.get(w.t1, f"/programmes/{pid}/findings") if f["id"] == fid)["can"]
    w.triage(pid, fid, decision="accept")


def test_the_job_does_not_undo_an_answer_given_meanwhile(w, db):  # noqa: F811
    pid = w.programme()
    e = w.post(w.t1, f"/programmes/{pid}/enroll", {"agree_to_rules": True, "independent": True})
    w.age(Enrollment, e["id"], agreed_rules_at=31)
    w.post(w.owner, f"/programmes/{pid}/enrollments/{e['id']}/vet", {"approve": True})
    lifecycle._close_request(db, e["id"], utcnow())  # the job listed the request before the owner answered
    db.commit()
    assert w.get(w.t1, f"/programmes/{pid}")["enrollment"]["status"] == "approved"


def test_home_takes_the_same_number_of_queries_for_many_programmes(w, db):  # noqa: F811
    from sqlalchemy import event

    def queries() -> int:
        n = []
        event.listen(core_db.get_engine(), "before_cursor_execute", fn := lambda *a: n.append(1))
        w.get(w.t1, "/mine")
        event.remove(core_db.get_engine(), "before_cursor_execute", fn)
        return len(n)

    w.ready(w.t1)
    one = queries()
    for _ in range(4):
        w.ready(w.t1)
    assert queries() <= one


@pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL"), reason="needs row locks (Postgres)")
def test_one_question_at_a_time(w, db):  # noqa: F811
    """A run takes up to a minute; questions sent meanwhile must not wait, each holding a database connection."""
    real_ground()
    pid = w.ready()
    w.target(pid)
    sid = w.post(w.t1, f"/programmes/{pid}/sessions")["id"]
    a, b = core_db.session_factory()(), core_db.session_factory()()
    try:
        sessions.ask(a, pid, w.t1.id, sid, "first")
        with pytest.raises(HTTPException) as e:
            sessions.ask(b, pid, w.t1.id, sid, "second")
        assert e.value.status_code == 409
    finally:
        b.rollback()
        a.rollback()
        a.close()
        b.close()


def test_job_still_closes_requests_nobody_answered(w, db):  # noqa: F811
    pid = w.programme()
    w.post(w.t1, f"/programmes/{pid}/enroll", {"agree_to_rules": True, "independent": True})
    assert api.advance_due(db, utcnow() + timedelta(days=31))["requests"] == 1
