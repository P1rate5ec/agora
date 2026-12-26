"""Both groups approve a program before it runs; what it writes stays vague until both groups signed."""
import json

import pytest
from fastapi import HTTPException

from agora.core.groups import remove_member
from agora.modules.neutralground import api, provider
from agora.modules.neutralground.models import GroundRun
from tests.neutralground.support import Http, make_admin, sha, two_groups


@pytest.fixture
def ground():
    p = provider.FakeGroundProvider(job=lambda inputs, cmd: {"sum.txt": b"secret-sum"})
    provider.set_provider(p)
    yield p
    provider.set_provider(None)


@pytest.fixture
def w(db, make_user, ground):
    return two_groups(db, make_user)


@pytest.fixture
def h(client):
    return Http(client)


def test_nothing_runs_until_the_other_group_approves(h, w, ground):
    calls = []
    ground.job = lambda inputs, cmd: calls.append((sorted(inputs), cmd)) or {"sum.txt": b"3"}
    sid = h.room(w)
    h.bring(w.am, w.ga, sid, "x.csv", b"1")
    h.bring(w.bm, w.gb, sid, "y.csv", b"2")
    r = h.propose(w.a, sid, args=["/in/a/x.csv"], summary="adds them")
    assert r["status"] == "proposed" and r["approved_by_groups"] == [w.ga.id] and not calls
    seen = h.runs(w.b, sid)[0]  # the approver reads the whole program, the arguments and the result names
    assert seen["program"] == "print(1)" and seen["command"] == ["python", "program.py", "/in/a/x.csv"]
    assert seen["output_files"] == ["sum.txt"] and seen["requested_by"] is None
    assert h.get(w.b, f"/sessions/{sid}")["waiting_for_me"] == ["approve"]
    for who in (w.a, w.a2):  # the proposing group cannot approve for the other one
        assert h.code(who, f"/runs/{r['run_id']}/approve") == 409
    assert h.code(w.bm, f"/runs/{r['run_id']}/approve") == 403 and not calls
    h.ok(w.b, f"/runs/{r['run_id']}/approve")
    assert calls == [(["a/x.csv", "b/y.csv"], ["python", "-I", "-c", "print(1)", "/in/a/x.csv"])]
    assert h.runs(w.a, sid)[0]["status"] == "succeeded"
    assert h.code(w.b2, f"/runs/{r['run_id']}/approve") == 409 and len(calls) == 1  # never twice


def test_outputs_are_masked_until_both_signed(h, w, ground):
    ground.job = lambda inputs, cmd: {"sum.txt": b"x" * 12_345}
    sid = h.room(w)
    rid = h.propose(w.a, sid)["run_id"]
    h.ok(w.b, f"/runs/{rid}/approve")
    out = h.runs(w.b, sid)[0]["outputs"][0]
    assert out["name"] == "sum.txt" and out["size"] is None and out["sha256"] is None
    assert out["size_band"] == "under 100 KB" and not out["downloadable"]
    digest = sha(b"x" * 12_345)
    for path in (f"/sessions/{sid}", f"/sessions/{sid}/runs", f"/sessions/{sid}/audit", f"/exports/{out['export_id']}"):
        text = json.dumps(h.get(w.b, path))
        assert digest not in text and "12345" not in text, path
    h.ok(w.a, f"/exports/{out['export_id']}/sign")
    assert h.code(w.a, f"/exports/{out['export_id']}/content", method="GET") == 409
    done = h.ok(w.b, f"/exports/{out['export_id']}/sign")
    assert done["status"] == "released" and done["sha256"] == digest and done["size"] == 12_345 and done["downloadable"]
    assert h.runs(w.a, sid)[0]["outputs"][0]["downloadable"]
    h.ok(w.a, f"/sessions/{sid}/wipe")  # the file is gone with the room: nothing may still offer it
    assert not h.get(w.b, f"/sessions/{sid}")["exports"][0]["downloadable"]
    assert not h.runs(w.b, sid)[0]["outputs"][0]["downloadable"]
    assert not h.get(w.b, f"/exports/{out['export_id']}")["downloadable"]


def test_a_program_cannot_talk_through_its_exit_code_or_its_file_sizes(h, w, ground, db):
    from agora.modules.neutralground.models import GroundRun

    ground.job = lambda inputs, cmd: {"a.txt": b"x" * 5, "b.txt": b"x" * 150_000}
    sid = h.room(w)
    rid = h.propose(w.a, sid, output_files=["a.txt", "b.txt"])["run_id"]
    h.ok(w.b, f"/runs/{rid}/approve")
    assert {o["size_band"] for o in h.runs(w.a, sid)[0]["outputs"]} == {"under 1 MB"}  # one band for the whole run
    r = db.get(GroundRun, rid)
    r.status, r.exit_code = "failed", 77
    db.commit()
    assert h.runs(w.a, sid)[0]["exit_code"] is None and h.runs(w.a, sid)[0]["status"] == "failed"


def test_undeclared_names_are_not_shown_and_undeclared_files_are_dropped(h, w, ground):
    ground.job = lambda inputs, cmd: {"patient-7-is-ill.txt": b"1"}
    sid = h.room(w)
    rid = h.propose(w.a, sid, output_files=None)["run_id"]
    h.ok(w.b, f"/runs/{rid}/approve")
    run = h.runs(w.b, sid)[0]
    assert run["outputs"][0]["name"] == "Result 1"
    assert "patient" not in json.dumps([run, h.get(w.b, f"/sessions/{sid}")])
    rid = h.propose(w.a, sid)["run_id"]  # agreed on sum.txt only
    h.ok(w.b, f"/runs/{rid}/approve")
    run = h.runs(w.b, sid)[1]
    assert run["status"] == "output_rejected" and run["outputs"] == []


def test_changed_files_void_the_approval(h, w):
    sid = h.room(w)
    h.bring(w.b, w.gb, sid, "y.csv", b"2")
    rid = h.propose(w.a, sid)["run_id"]
    h.bring(w.b, w.gb, sid, "y.csv", b"3")  # swapped after the proposal
    assert h.runs(w.a, sid)[0]["status"] == "outdated"
    assert h.code(w.b, f"/runs/{rid}/approve") == 409


def test_run_sees_exactly_the_uploaded_files(h, w, ground):
    sid = h.room(w)
    h.bring(w.a, w.ga, sid, "x.csv", b"1")
    rid = h.propose(w.a, sid)["run_id"]
    ref = next(iter(ground.grounds))
    ground.stage(ref, "b", "smuggled.csv", b"not on anyone's list")
    h.ok(w.b, f"/runs/{rid}/approve")
    assert h.runs(w.a, sid)[0]["status"] == "error"


def test_decline_and_withdraw(h, w):
    sid = h.room(w)
    first, second = h.propose(w.a, sid)["run_id"], h.propose(w.a, sid)["run_id"]
    assert h.ok(w.b, f"/runs/{first}/decline")["status"] == "declined"
    assert h.ok(w.a2, f"/runs/{second}/decline")["status"] == "withdrawn"
    assert h.code(w.b, f"/runs/{first}/approve") == 409


def test_a_proposer_who_lost_admin_no_longer_counts(h, w, db):
    sid = h.room(w)
    rid = h.propose(w.a2, sid)["run_id"]
    remove_member(db, w.ga.id, w.a2.id)
    db.commit()
    assert h.runs(w.b, sid)[0]["approved_by_groups"] == []
    assert h.ok(w.b, f"/runs/{rid}/approve")["status"] == "proposed"
    h.ok(w.a, f"/runs/{rid}/approve")
    assert h.runs(w.b, sid)[0]["status"] == "succeeded"


def test_without_approval_only_when_both_agreed_to_it(h, w):
    sid = h.room(w, run_approval=False)  # the other group accepted a session that says so
    assert h.get(w.b, f"/sessions/{sid}")["run_approval"] is False
    h.propose(w.a, sid)
    assert h.runs(w.b, sid)[0]["status"] == "succeeded"


def test_the_one_shot_call_is_for_rooms_a_module_opened(h, w, db):
    sid = h.room(w)
    with pytest.raises(HTTPException) as e:
        api.run_job(db, sid, w.a.id, ["true"])
    assert e.value.status_code == 403
    s = api.open_session(db, w.ga.id, w.gb.id, w.a.id, "score")
    api.accept_session(db, s["session_id"], w.b.id)
    assert api.run_job(db, s["session_id"], w.a.id, ["true"])["status"] == "succeeded"
    db.commit()
    # and in that same room members cannot propose programs of their own
    assert h.code(w.a, f"/sessions/{s['session_id']}/runs", {"program": "print(1)"}) == 409  # only through that module


def test_bad_programs_are_refused(h, w):
    sid = h.room(w)
    bad = [{"program": None}, {"command": ["ls"]}, {"program": "a\x00b"}, {"output_files": ["../x"]},
           {"output_files": []}, {"timeout_s": 80_000}, {"program": "é" * 40_000}]
    for body in bad:
        assert h.code(w.a, f"/sessions/{sid}/runs", {"program": "print(1)", "output_files": ["o"], **body}) == 400, body
    for _ in range(5):
        h.propose(w.a, sid)
    assert h.code(w.a, f"/sessions/{sid}/runs", {"program": "print(1)"}) == 409


def test_wipe_while_running_keeps_nothing(h, w, ground, db):
    sid = h.room(w)

    def job(inputs, cmd):  # an admin wipes from another request while the program runs
        h.ok(w.b2, f"/sessions/{sid}/wipe")
        return {"sum.txt": b"3"}

    ground.job = job
    rid = h.propose(w.a, sid)["run_id"]
    h.ok(w.b, f"/runs/{rid}/approve")
    run = h.runs(w.a, sid)[0]
    assert run["status"] == "error" and run["info"]["note"] == "room_closed" and run["outputs"] == []
    s = h.get(w.a, f"/sessions/{sid}")
    assert s["status"] == "wiped" and s["exports"] == []


def test_files_cannot_change_while_a_program_runs(h, w, ground):
    sid = h.room(w)
    h.bring(w.b, w.gb, sid, "y.csv", b"2")
    item = h.get(w.b, f"/sessions/{sid}")["my_manifest"][0]["item_id"]
    seen = []

    def job(inputs, cmd):
        seen.append(h.code(w.b, f"/sessions/{sid}/manifest/{item}", method="DELETE"))
        seen.append(h.runs(w.a, sid)[0]["status"])
        return {}

    ground.job = job
    h.ok(w.b, f"/runs/{h.propose(w.a, sid)['run_id']}/approve")
    assert seen == [409, "running"]


def test_a_crashed_run_is_marked_and_not_repeated(h, w, db, ground):
    from datetime import timedelta

    from agora.core.ids import utcnow
    from agora.modules.neutralground import runs

    sid = h.room(w)
    rid = h.propose(w.a, sid)["run_id"]
    r = db.get(GroundRun, rid)
    r.status, r.started_at, r.timeout_s = "running", utcnow() - timedelta(hours=2), 60
    db.commit()
    runs.execute(db, rid)  # the outbox delivers it again: nothing happens
    assert db.get(GroundRun, rid).status == "running"
    api.expire_due(db)
    db.commit()
    assert h.runs(w.b, sid)[0]["info"]["note"] == "interrupted"


def test_one_person_never_stands_for_both_groups(h, w, db):
    sid = h.room(w)
    rid = h.propose(w.a2, sid)["run_id"]
    # a2 joins the other group as an admin, too: no say for either side while in both
    make_admin(db, w.gb.id, w.a2.id)
    db.commit()
    assert h.code(w.a2, f"/runs/{rid}/approve") == 403
    # then leaves the first group: the old approval is gone, and only one side is approved by the new one
    remove_member(db, w.ga.id, w.a2.id)
    db.commit()
    assert h.ok(w.a2, f"/runs/{rid}/approve")["status"] == "proposed"
