"""Found while walking Score against Postgres and real containers: people who leave between two approvals, a block that
must stay unspoken, uploads that must not stop the server, and requests that meet at the same moment."""
from __future__ import annotations

import asyncio
import hashlib
import subprocess
import sys
import threading

import pytest

from agora.core.db import session_factory
from agora.core.groups import add_member, membership
from agora.modules.moderation import service as mod
from agora.modules.score import ground_job, locking, scorer, service
from tests.conftest import _PG_URL, auth

from .test_flow import SCHEMA, H, _setup

P = "/v1/score/proposals"
postgres_only = pytest.mark.skipif(not _PG_URL, reason="needs AGORA_TEST_DATABASE_URL (real row locks)")


def test_another_admin_stands_in_when_the_first_one_left(db, make_user, client):
    ma, da, _o, gm, _gd, pid = _setup(db, make_user, client)
    second = make_user("Second")
    add_member(db, gm.id, second.id, "admin")
    membership(db, gm.id, ma.id).role = "member"
    db.commit()
    r = client.post(f"{P}/{pid}/approve", headers=auth(da))
    assert r.status_code == 200 and r.json()["status"] == "open", r.text


def test_a_priced_score_is_not_moved_to_another_person(db, make_user, client):
    ma, da, _o, gm, _gd, pid = _setup(db, make_user, client, price_minor=5000)
    add_member(db, gm.id, make_user("Second").id, "admin")
    membership(db, gm.id, ma.id).role = "member"
    db.commit()
    r = client.post(f"{P}/{pid}/approve", headers=auth(da))
    assert r.status_code == 409 and "propose it again" in r.json()["detail"]


def test_a_block_is_never_named(db, make_user, client):
    ma, da, _o, _gm, _gd, pid = _setup(db, make_user, client)
    mod.block(db, ma.id, da.id)
    db.commit()
    r = client.post(f"{P}/{pid}/approve", headers=auth(da))
    assert r.status_code == 409 and "block" not in r.text


def test_a_listed_file_that_never_arrived_can_be_replaced(db, make_user, client):
    ma, da, _o, gm, _gd, pid = _setup(db, make_user, client)
    client.post(f"{P}/{pid}/approve", headers=auth(da))
    scorer.set_scorer(scorer.GroundScorer())
    try:
        for name in ("wrong.py", "score.py"):
            r = client.post(f"{P}/{pid}/manifest", json={"group_id": gm.id, "items": [{"name": name, "sha256": H}]},
                            headers=auth(ma))
            assert r.status_code == 200, r.text
        assert [f["name"] for f in r.json()["my_files"]] == ["score.py"]
    finally:
        scorer.set_scorer(None)


def test_uploads_do_not_run_on_the_event_loop(db, make_user, client, monkeypatch):
    """A lock wait or a slow disk on the event loop would stop every other request of the server."""
    ma, _da, _o, gm, _gd, pid = _setup(db, make_user, client)
    seen = []

    def stage(*_a):
        try:
            asyncio.get_running_loop()
            seen.append("loop")
        except RuntimeError:
            seen.append("thread")
        return {}

    monkeypatch.setattr(service, "stage_input", stage)
    client.post(f"{P}/{pid}/inputs?group_id={gm.id}&name=x", content=b"x", headers=auth(ma))
    assert seen == ["thread"]


def test_the_program_can_use_files_next_to_it(tmp_path):
    for d in ("a", "b", "out", "work"):
        (tmp_path / d).mkdir()
    (tmp_path / "a" / "helper.py").write_text("VALUE = 0.5\n")
    (tmp_path / "a" / "score.py").write_text("import helper, sys\nassert __name__ == '__main__' and len(sys.argv) == 2\n"
                                             "print('{\"accuracy\": %s}' % helper.VALUE)\n")
    cmd = scorer.GroundScorer().command(SCHEMA)
    assert all(len(c) <= 4096 for c in cmd)  # the ground refuses longer arguments
    paths = {"/in/a/score.py": "a/score.py", "/in/b": "b", "/out": "out", "/work": "work"}
    cmd = [sys.executable, *[str(tmp_path / paths[c]) if c in paths else c for c in cmd[1:]]]
    assert subprocess.run(cmd, check=False).returncode == 0
    assert (tmp_path / "out" / "sheet.json").read_text() == '{"accuracy":0.5}'
    assert ground_job.MAX_BYTES == 1024


@postgres_only
def test_two_scores_of_one_pair_approved_at_once(db, make_user, client):
    ma, da, _o, gm, gd, pid = _setup(db, make_user, client)
    pids = [pid]
    for _ in range(5):
        pids.append(client.post(P, json={"model_group_id": gm.id, "data_group_id": gd.id, "title": "Again", "metrics": [
            "accuracy"], "sheet_schema": SCHEMA}, headers=auth(ma)).json()["id"])
    start, out = threading.Barrier(len(pids)), []

    def go(p):
        start.wait()
        out.append(client.post(f"{P}/{p}/approve", headers=auth(da)).status_code)

    ts = [threading.Thread(target=go, args=(p,)) for p in pids]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert out == [200] * len(pids)


@postgres_only
def test_a_request_during_a_long_run_is_answered_not_parked(db, make_user, client, monkeypatch):
    ma, da, _o, gm, _gd, pid = _setup(db, make_user, client)
    client.post(f"{P}/{pid}/approve", headers=auth(da))
    monkeypatch.setattr(locking, "WAIT_MS", 300)
    other = session_factory()()
    try:
        service.lock(other, pid)  # what a run holds while the program works
        r = client.post(f"{P}/{pid}/wipe", headers=auth(ma))
        assert r.status_code == 409 and "in progress" in r.json()["detail"]
    finally:
        other.rollback()
        other.close()
    data = b"x"
    assert client.post(f"{P}/{pid}/manifest", json={"group_id": gm.id, "items": [
        {"name": "x", "sha256": hashlib.sha256(data).hexdigest()}]}, headers=auth(ma)).status_code == 200
