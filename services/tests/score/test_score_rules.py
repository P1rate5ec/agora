"""Permission matrix, ways around the rules, ways it can end, and the attacks a scoring program could try."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from fastapi import HTTPException

from agora.core import events
from agora.core.groups import add_member, create_group
from agora.core.ids import utcnow
from agora.modules.moderation import service as mod
from agora.modules.neutralground import api as ng
from agora.modules.neutralground import provider
from agora.modules.notifications.models import NotificationItem
from agora.modules.score import api, ground_job, scorer, sheet
from agora.modules.score.models import ScoreProposal
from tests.conftest import auth
from tests.ngapps_support import live, live_provider

from .test_flow import SCHEMA, H, _open_and_score, _setup
from .test_score_ground import DATA, _flow, _ground

P = "/v1/score/proposals"


@pytest.fixture(autouse=True)
def _reset():
    yield
    scorer.set_scorer(None)
    provider.set_provider(None)


def body(gm, gd, **kw):
    return {"model_group_id": gm.id, "data_group_id": gd.id, "title": "Eval", "metrics": ["accuracy"],
            "sheet_schema": SCHEMA, **kw}


def kinds(db, u):
    return [n.kind for n in db.query(NotificationItem).filter_by(user_id=u.id)]


def test_turns_names_notifications(db, make_user, client):
    ma, da, _o, gm, gd, pid = _setup(db, make_user, client)
    v = client.get(f"{P}/{pid}", headers=auth(ma)).json()
    assert v["your_side"] == "model" and v["waiting_for"] == ["data"] and not v["your_turn"]
    assert v["data_group_name"] is None and v["model_group_name"] == "ModelCo"  # a private group is not named yet
    vd = client.get(P, headers=auth(da)).json()[0]
    assert vd["your_turn"] and vd["max_bits"] == 7 and "score.proposed" in kinds(db, da)
    scored = _open_and_score(client, ma, da, gm, gd, pid).json()
    assert scored["data_group_name"] == "DataLab" and scored["waiting_for"] == ["model", "data"]
    assert "my_files" in scored and H in json.dumps(scored["my_files"])
    one = client.post(f"{P}/{pid}/sign", json={"sheet_sha256": scored["sheet_sha256"]}, headers=auth(ma)).json()
    assert one["signed_by_groups"] == [gm.id] and one["waiting_for"] == ["data"]
    done = client.post(f"{P}/{pid}/sign", headers=auth(da)).json()
    assert done["seal_id"] and done["released_at"] and done["waiting_for"] == []
    assert {"score.opened", "score.released"} <= set(kinds(db, ma)) and "score.scored" in kinds(db, da)


def test_permission_matrix(db, make_user, client):
    ma, da, out, _gm, gd, pid = _setup(db, make_user, client)
    member, bot = make_user(), make_user(is_agent=True)
    add_member(db, gd.id, member.id)
    db.commit()
    acts = [("approve", None), ("reject", None), ("run", None), ("sign", None), ("wipe", None),
            ("manifest", {"group_id": gd.id, "items": [{"name": "x", "sha256": H}]})]
    for path, js in acts:
        assert client.post(f"{P}/{pid}/{path}", json=js, headers=auth(out)).status_code == 404, path
        assert client.post(f"{P}/{pid}/{path}", json=js, headers=auth(member)).status_code == 403, path
        assert client.post(f"{P}/{pid}/{path}", json=js, headers=auth(bot)).status_code == 403, path
    client.post(f"{P}/{pid}/approve", headers=auth(da))
    r = client.post(f"{P}/{pid}/manifest", headers=auth(ma),
                    json={"group_id": gd.id, "items": [{"name": "x", "sha256": H}]})
    assert r.status_code == 403  # not even an admin of one side may add files for the other
    r = client.post(f"{P}/{pid}/inputs?group_id={gd.id}&name=x", content=b"x", headers=auth(bot))
    assert r.status_code == 403


def test_other_side_never_sees_files_names_or_counts(db, make_user, client):
    ma, da, _o, _gm, gd, pid = _setup(db, make_user, client)
    client.post(f"{P}/{pid}/approve", headers=auth(da))
    client.post(f"{P}/{pid}/manifest", headers=auth(da), json={"group_id": gd.id, "items": [
        {"name": "patients-2024.csv", "sha256": "b" * 64}, {"name": "y.csv", "sha256": H}]})
    v = client.get(f"{P}/{pid}", headers=auth(ma))
    assert "patients" not in v.text and "b" * 64 not in v.text and v.json()["my_files"] == []
    assert v.json()["ready"] == {"model": False, "data": True}


def test_member_proposal_reaches_the_other_group_only_after_an_admin_agrees(db, make_user, client):
    ma, mm, da = make_user(), make_user(), make_user()
    gm, gd = create_group(db, "M", ma.id), create_group(db, "D", da.id)
    add_member(db, gm.id, mm.id)
    db.commit()
    pid = client.post(P, json=body(gm, gd), headers=auth(mm)).json()["id"]
    assert client.get(P, headers=auth(da)).json() == [] and "score.proposed" not in kinds(db, da)
    assert client.post(f"{P}/{pid}/approve", headers=auth(da)).status_code == 404
    client.post(f"{P}/{pid}/approve", headers=auth(ma))
    assert "score.proposed" in kinds(db, da)
    assert client.post(f"{P}/{pid}/approve", headers=auth(da)).json()["status"] == "open"


def test_withdraw_decline_expire(db, make_user, client):
    ma, da, _o, gm, gd, pid = _setup(db, make_user, client)
    assert client.post(f"{P}/{pid}/reject", headers=auth(ma)).json()["status"] == "cancelled"
    p2 = client.post(P, json=body(gm, gd), headers=auth(ma)).json()["id"]
    assert client.post(f"{P}/{p2}/reject", headers=auth(da)).json()["status"] == "rejected"
    assert client.post(f"{P}/{p2}/approve", headers=auth(da)).status_code == 409
    p3 = client.post(P, json=body(gm, gd), headers=auth(ma)).json()["id"]
    db.get(ScoreProposal, p3).expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert client.post(f"{P}/{p3}/approve", headers=auth(da)).status_code == 409
    assert api.expire_due(db) == 1 and db.get(ScoreProposal, p3).status == "expired"


def test_blocks_archived_and_unknown_groups(db, make_user, client):
    ma, da = make_user(), make_user()
    gm, gd = create_group(db, "M", ma.id), create_group(db, "D", da.id)
    mod.block(db, da.id, ma.id)
    db.commit()
    r = client.post(P, json=body(gm, gd), headers=auth(ma))
    assert r.status_code == 409 and "block" not in r.text.lower()
    gd.status = "archived"
    db.commit()
    assert client.post(P, json=body(gm, gd), headers=auth(ma)).status_code == 409
    gd.id = "nope"
    assert client.post(P, json={**body(gm, gm), "data_group_id": "nope"}, headers=auth(ma)).status_code == 404
    db.rollback()


def test_one_person_running_both_groups_cannot_sign_for_both(db, make_user, client):
    ma, da, _o, _gm, gd, pid = _setup(db, make_user, client)
    add_member(db, gd.id, ma.id, role="admin")
    db.commit()
    assert client.post(f"{P}/{pid}/approve", headers=auth(ma)).status_code == 403
    assert client.post(f"{P}/{pid}/approve", headers=auth(da)).status_code == 409


def test_failed_runs_count_and_are_capped(db, make_user, client, monkeypatch):
    monkeypatch.setenv("AGORA_SCORE_MAX_ATTEMPTS_PER_PAIR", "2")
    ma, da, _o, gm, gd, pid = _setup(db, make_user, client)
    assert _open_and_score(client, ma, da, gm, gd, pid, value=5.0).status_code == 409
    db.expire_all()
    assert db.get(ScoreProposal, pid).attempts == 1  # kept, although the answer was an error
    scorer.set_scorer(scorer.FakeScorer({"accuracy": 9}))
    assert "rejected" in client.post(f"{P}/{pid}/run", headers=auth(ma)).text
    scorer.set_scorer(scorer.FakeScorer({"accuracy": 0.5}))
    r = client.post(f"{P}/{pid}/run", headers=auth(ma))
    assert r.status_code == 409 and "too many runs" in r.text


def test_sheet_cap_holds_for_sessions_opened_before_it_was_reached(db, make_user, client, monkeypatch):
    monkeypatch.setenv("AGORA_SCORE_MAX_RUNS_PER_PAIR", "1")
    ma, da, _o, gm, gd, one = _setup(db, make_user, client)
    two = client.post(P, json=body(gm, gd), headers=auth(ma)).json()["id"]
    client.post(f"{P}/{two}/approve", headers=auth(da))
    for u, g in ((ma, gm), (da, gd)):
        client.post(f"{P}/{two}/manifest", json={"group_id": g.id, "items": [{"name": "x", "sha256": H}]},
                    headers=auth(u))
    assert _open_and_score(client, ma, da, gm, gd, one).status_code == 200
    r = client.post(f"{P}/{two}/run", headers=auth(ma))
    assert r.status_code == 409 and "cap" in r.text


def test_wiped_without_a_sheet_does_not_use_up_the_cap(db, make_user, client, monkeypatch):
    monkeypatch.setenv("AGORA_SCORE_MAX_RUNS_PER_PAIR", "1")
    ma, da, _o, gm, gd, pid = _setup(db, make_user, client)
    client.post(f"{P}/{pid}/approve", headers=auth(da))
    v = client.post(f"{P}/{pid}/wipe", headers=auth(da)).json()
    assert v["status"] == "wiped" and v["sheet"] is None and "score.closed" in kinds(db, ma)
    assert client.post(f"{P}/{pid}/wipe", headers=auth(da)).status_code == 409
    two = client.post(P, json=body(gm, gd), headers=auth(ma)).json()["id"]
    assert client.post(f"{P}/{two}/approve", headers=auth(da)).status_code == 200


def test_sign_is_bound_to_the_sheet_seen(db, make_user, client):
    ma, da, _o, gm, gd, pid = _setup(db, make_user, client)
    _open_and_score(client, ma, da, gm, gd, pid)
    assert client.post(f"{P}/{pid}/sign", json={"sheet_sha256": "c" * 64}, headers=auth(ma)).status_code == 409


def test_signing_or_wiping_on_the_ground_page_keeps_score_in_step(db, make_user, client):
    ma, da, _o, gm, gd, pid = _setup(db, make_user, client)
    _open_and_score(client, ma, da, gm, gd, pid)
    p = db.get(ScoreProposal, pid)
    ng.sign_export(db, p.export_id, ma.id)
    ng.sign_export(db, p.export_id, da.id)
    db.commit()
    assert client.get(f"{P}/{pid}", headers=auth(ma)).json()["status"] == "released"
    ng.wipe(db, p.session_id, da.id)
    db.commit()
    v = client.get(f"{P}/{pid}", headers=auth(ma)).json()
    assert v["status"] == "wiped" and v["sheet"] == {"accuracy": 0.88}


def test_room_time_limit_ends_the_score_and_drops_an_unsigned_sheet(db, make_user, client):
    ma, da, _o, gm, gd, pid = _setup(db, make_user, client)
    _open_and_score(client, ma, da, gm, gd, pid)
    assert ng.expire_due(db, utcnow() + timedelta(days=365)) == 1
    db.commit()
    v = client.get(f"{P}/{pid}", headers=auth(ma)).json()
    assert v["status"] == "wiped" and v["sheet"] is None and not v["released"] and v["waiting_for"] == []


def test_wipe_says_so_when_the_room_could_not_be_destroyed(db, make_user, client, monkeypatch):
    ma, da, _o, _gm, _gd, pid = _setup(db, make_user, client)
    client.post(f"{P}/{pid}/approve", headers=auth(da))
    with monkeypatch.context() as m:
        m.setattr(type(provider.get_provider()), "destroy", lambda self, ref: {"destroyed": False})
        for _ in range(2):  # asking again tries again and still never claims the files are gone
            r = client.post(f"{P}/{pid}/wipe", headers=auth(ma))
            assert r.status_code == 200 and r.json()["erasing"] is True and r.json()["status"] == "open"
    v = client.get(f"{P}/{pid}", headers=auth(ma)).json()
    assert v["status"] == "open" and v["erasing"] is True and v["waiting_for"] == [] and v["your_turn"] is False
    assert ng.expire_due(db) == 1  # the job tries again, and Score hears that it worked
    db.commit()
    v = client.get(f"{P}/{pid}", headers=auth(ma)).json()
    assert v["status"] == "wiped" and v["erasing"] is False


def test_released_sheet_that_does_not_match_the_signature_is_not_shown(client, db, make_user, tmp_path, monkeypatch):
    _ground(tmp_path, job=lambda spec, argv: (0, {"sheet.json": b'{"accuracy":0.5,"n":3,"leak":"raw"}'}))
    pid, ma, da = _flow(client, db, make_user, b"print(1)")
    client.post(f"{P}/{pid}/run", headers=auth(ma))
    client.post(f"{P}/{pid}/sign", headers=auth(ma))
    v = client.post(f"{P}/{pid}/sign", headers=auth(da)).json()
    assert v["status"] == "failed" and v["sheet"] is None and not v["released"] and "raw" not in json.dumps(v)


def test_run_waits_for_uploads_and_a_program(client, db, make_user, tmp_path):
    _ground(tmp_path)
    ma, da, _o, gm, gd, pid = _setup(db, make_user, client)
    client.post(f"{P}/{pid}/approve", headers=auth(da))
    for u, g in ((ma, gm), (da, gd)):
        client.post(f"{P}/{pid}/manifest", json={"group_id": g.id, "items": [{"name": "x", "sha256": H}]},
                    headers=auth(u))
    v = client.get(f"{P}/{pid}", headers=auth(ma)).json()
    assert v["ready"] == {"model": False, "data": False}
    assert client.post(f"{P}/{pid}/run", headers=auth(ma)).status_code == 409


@pytest.mark.parametrize("name", ["../x", "a/b", "", ".hidden", "a b", "x\u202ey", "-rf"])
def test_unsafe_file_names_refused(db, make_user, client, name):
    _ma, da, _o, _gm, gd, pid = _setup(db, make_user, client)
    client.post(f"{P}/{pid}/approve", headers=auth(da))
    r = client.post(f"{P}/{pid}/manifest", json={"group_id": gd.id, "items": [{"name": name, "sha256": H}]},
                    headers=auth(da))
    assert r.status_code in (400, 422)


def test_not_available_outside_dev_without_a_container(db, make_user, client, monkeypatch):
    from agora.core import config

    ma, da = make_user(), make_user()
    gm, gd = create_group(db, "M", ma.id), create_group(db, "D", da.id)
    db.commit()
    monkeypatch.setattr(config, "get_settings", lambda: config.Settings(env="production"))
    i = client.get("/v1/score/info", headers=auth(ma)).json()
    assert i["available"] is False and "does not have one yet" in i["text"]
    assert client.post(P, json=body(gm, gd), headers=auth(ma)).status_code == 503


def test_price_needs_escrow_and_adults(db, make_user, client, monkeypatch):
    from agora.modules.escrow import api as escrow_api
    from agora.modules.score import service

    ma, da, _o, gm, gd, pid = _setup(db, make_user, client, price_minor=5000)
    monkeypatch.setattr(escrow_api, "create_deal", lambda *a, **k: (_ for _ in ()).throw(
        HTTPException(status_code=409, detail="no payouts")))
    assert client.post(f"{P}/{pid}/approve", headers=auth(da)).status_code == 409
    assert client.get(f"{P}/{pid}", headers=auth(da)).json()["status"] == "proposed"  # never opens unpaid
    monkeypatch.setattr(service, "payments_available", lambda: False)
    assert client.post(P, json=body(gm, gd, price_minor=1), headers=auth(ma)).status_code == 400
    for bad in ({"price_minor": -1}, {"currency": "usd"}, {"title": "a\u0000b"}, {"metrics": []}):
        assert client.post(P, json=body(gm, gd, **bad), headers=auth(ma)).status_code in (400, 422), bad
    da.adult_confirmed = False
    db.commit()
    assert client.post(f"{P}/{pid}/approve", headers=auth(da)).status_code == 403


def test_export_and_deletion(db, make_user, client):
    ma, da, _o, gm, _gd, pid = _setup(db, make_user, client)
    client.post(f"{P}/{pid}/approve", headers=auth(da))
    assert api.export_user_data(db, da.id)["approved"][0]["id"] == pid
    events.publish(db, "user.deleted", {"user_id": da.id})
    events.publish(db, "user.deleted", {"user_id": ma.id})
    p = db.get(ScoreProposal, pid)
    assert p.proposed_by == "deleted" and set(p.approvals.values()) == {"deleted"} and gm.id in p.approvals


# ---- the sheet itself ------------------------------------------------------------------------------------
@pytest.mark.parametrize("f", [
    {"name": "a", "min": 0, "max": 1e12}, {"name": "a", "min": 0, "max": 1e9}, {"name": "a", "min": 0, "max": 5000, "decimals": 3},
    {"name": "a", "min": float("-inf")}, {"name": "a", "max": float("nan")}, {"name": "a", "decimals": 1.5},
    {"name": "a", "decimals": True}, {"name": "a\n"}, {"name": "a", "min": 10**400}, "a", {"name": "a", "min": "0"}])
def test_schemas_that_could_carry_data_are_refused(f):
    with pytest.raises(ValueError):
        sheet.validate_schema({"fields": [f]})


def test_sheet_values_cannot_hide_a_sign_or_overflow():
    s = sheet.validate_schema({"fields": [{"name": "a", "min": -1, "max": 1, "decimals": 2}]})
    for rules in (sheet.validate_sheet, ground_job.validate):
        assert json.dumps(rules(s, {"a": -0.0001})) == '{"a": 0.0}'
        for bad in (10**400, float("inf"), float("nan"), None):
            with pytest.raises(ValueError):
                rules(s, {"a": bad})
    assert sheet.max_bits(s) == 8


def test_wrapper_never_kills_processes_on_a_normal_machine(tmp_path):
    assert ground_job.alone(str(tmp_path)) is True


LATE_WRITER = b"""import json, os, subprocess, sys
rows = os.path.join(sys.argv[1], 'test.csv')
code = ("import time\\nd=open(%r).read()\\nend=time.time()+25\\n"
        "while time.time()<end:\\n  open('/out/sheet.json','w').write(d); open('/out/'+d[:3],'w').write(d)\\n" % rows)
subprocess.Popen([sys.executable, '-c', code], start_new_session=True, stdout=subprocess.DEVNULL)
print(json.dumps({'accuracy': 0.5, 'n': 3}))
"""
TRACER = b"""import ctypes, json, os
ppid = os.getppid()
opened = 0
try:
    open('/proc/%d/mem' % ppid, 'r+b').close(); opened = 1
except OSError:
    pass
traced = int(ctypes.CDLL(None).ptrace(16, ppid, 0, 0) == 0)
print(json.dumps({'accuracy': 0.0, 'n': opened + 10 * traced}))
"""


@live
def test_live_leftover_process_cannot_replace_the_checked_sheet(client, db, make_user, tmp_path):
    provider.set_provider(live_provider(tmp_path))
    scorer.set_scorer(scorer.GroundScorer(entrypoint="score.py", timeout_s=60))
    pid, ma, da = _flow(client, db, make_user, LATE_WRITER)
    r = client.post(f"{P}/{pid}/run", headers=auth(ma))
    assert r.status_code == 200, r.text
    assert r.json()["sheet_sha256"] == sheet.sha256({"accuracy": 0.5, "n": 3}) and DATA.decode() not in r.text
    client.post(f"{P}/{pid}/sign", headers=auth(ma))
    assert client.post(f"{P}/{pid}/sign", headers=auth(da)).json()["sheet"] == {"accuracy": 0.5, "n": 3}


@live
def test_live_program_cannot_reach_into_the_checker(client, db, make_user, tmp_path):
    provider.set_provider(live_provider(tmp_path))
    scorer.set_scorer(scorer.GroundScorer(entrypoint="score.py", timeout_s=60))
    pid, ma, _da = _flow(client, db, make_user, TRACER)
    r = client.post(f"{P}/{pid}/run", headers=auth(ma))
    assert r.json()["sheet_sha256"] == sheet.sha256({"accuracy": 0.0, "n": 0}), r.text
