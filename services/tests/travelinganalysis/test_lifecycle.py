"""Over HTTP: who may do and see what, every way a package ends, and that its code never outlives it."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import text

from agora.core import events
from agora.core.groups import add_member, create_group
from agora.core.ids import utcnow
from agora.modules.moderation import service as mod
from agora.modules.notifications.models import NotificationItem
from agora.modules.travelinganalysis import api, runner, store
from agora.modules.travelinganalysis.models import AnalysisPackage
from tests.conftest import auth

from .test_travelinganalysis import CODE, MANIFEST, OK, SHA, world  # noqa: F401 - fixture

T = "/v1/travelinganalysis"


def make_dataset(client, w, listed=True, title="Held-out scores"):
    r = client.post(f"{T}/datasets", headers=auth(w["owner"]), json={
        "owner_group_id": w["g"].id, "title": title, "description": "2025, no names", "listed": listed})
    assert r.status_code == 200, r.text
    did = r.json()["dataset_id"]
    assert client.post(f"{T}/datasets/{did}/files?name=secret-rows.csv", content=b"x,y\n1,2\n",
                       headers=auth(w["owner"])).status_code == 200
    return did


def send(client, w, did, upload=True):
    r = client.post(f"{T}/packages", headers=auth(w["req"]), json={
        "owner_group_id": w["g"].id, "title": "AUC", "code_sha256": SHA, "manifest": MANIFEST, "data_ref": did})
    assert r.status_code == 200, r.text
    pid = r.json()["package_id"]
    if upload:
        assert client.post(f"{T}/packages/{pid}/archive", content=CODE, headers=auth(w["req"])).status_code == 200
    return pid


def released(client, w, did):
    pid = send(client, w, did)
    client.post(f"{T}/packages/{pid}/review", json=OK, headers=auth(w["owner"]))
    rid = client.post(f"{T}/packages/{pid}/run", headers=auth(w["owner"])).json()["result_id"]
    return pid, client.post(f"{T}/results/{rid}/decide", json={"release": True}, headers=auth(w["owner"]))


def view(client, pid, u):
    return client.get(f"{T}/packages/{pid}", headers=auth(u)).json()


def kinds(db, u):
    return [n.kind for n in db.query(NotificationItem).filter_by(user_id=u.id)]


def test_whole_life(client, db, world):  # noqa: F811
    w = world
    did = make_dataset(client, w)
    pid = send(client, w, did, upload=False)
    v = view(client, pid, w["req"])
    assert v["next_step"] == "upload" and v["your_turn"] and v["dataset_title"] == "Held-out scores"
    assert client.get(f"{T}/packages", headers=auth(w["owner"])).json() == []  # nothing to review yet
    assert "travelinganalysis.submitted" not in kinds(db, w["owner"])
    client.post(f"{T}/packages/{pid}/archive", content=CODE, headers=auth(w["req"]))
    assert "travelinganalysis.submitted" in kinds(db, w["owner"])
    v = view(client, pid, w["owner"])
    assert v["your_turn"] and v["next_step"] == "review" and v["code_files"][0]["path"] == "score.py"
    assert v["requester_name"] == "Req" and v["earlier_releases"] == 0
    code = client.get(f"{T}/packages/{pid}/code?path=score.py", headers=auth(w["owner"])).json()
    assert code["text"] == "print(1)" and code["hidden_characters"] is False
    assert client.get(f"{T}/packages/{pid}/archive", headers=auth(w["owner"])).content == CODE
    for body in ({"approve": True}, {"approve": True, "code_sha256": "0" * 64}):
        assert client.post(f"{T}/packages/{pid}/review", json=body, headers=auth(w["owner"])).status_code == 409
    client.post(f"{T}/packages/{pid}/review", json=OK, headers=auth(w["owner"]))
    run = client.post(f"{T}/packages/{pid}/run", headers=auth(w["owner"])).json()
    seen = view(client, pid, w["req"])
    assert seen["status"] == "approved" and seen["results"] == [] and seen["next_step"] == "run"
    assert client.get(f"{T}/packages", headers=auth(w["req"])).json()[0]["status"] == "approved"
    log = client.get(f"{T}/packages/{pid}/audit", headers=auth(w["req"]))
    assert "ran" not in [a["action"] for a in log.json()] and w["owner"].id not in log.text
    r = client.post(f"{T}/results/{run['result_id']}/decide", json={"release": True}, headers=auth(w["owner"])).json()
    assert r["status"] == "released" and r["sha256"] and r["seal_id"]
    assert view(client, pid, w["req"])["results"][0]["rows"][0] == ["north", 120, 0.81]
    assert not store.has_archive(pid)
    assert client.get(f"{T}/packages/{pid}/code?path=score.py", headers=auth(w["owner"])).status_code == 404


def test_permission_matrix(client, db, world, make_user):  # noqa: F811
    w = world
    bot = make_user(is_agent=True)
    db.commit()
    pid = send(client, w, make_dataset(client, w))
    owner_only = [("post", "/review", OK), ("post", "/run", None)]
    for m, path, js in [*owner_only, ("get", "/code?path=score.py", None), ("get", "/archive", None), ("post", "/withdraw", None)]:
        kw = {"json": js} if js else {}
        for u, want in ((w["member"], 403), (w["outsider"], 404), (bot, 403)):
            assert getattr(client, m)(f"{T}/packages/{pid}{path}", headers=auth(u), **kw).status_code == want, (path, want)
    for m, path, js in owner_only:
        assert getattr(client, m)(f"{T}/packages/{pid}{path}", headers=auth(w["req"]),
                                  **({"json": js} if js else {})).status_code == 403
    assert client.get(f"{T}/packages/{pid}/audit", headers=auth(w["outsider"])).status_code == 404


def test_requester_who_joins_the_owner_group_decides_nothing_and_sees_nothing_early(client, db, world):  # noqa: F811
    w = world
    pid = send(client, w, make_dataset(client, w))
    add_member(db, w["g"].id, w["req"].id, role="admin")
    db.commit()
    assert client.post(f"{T}/packages/{pid}/review", json=OK, headers=auth(w["req"])).status_code == 403
    client.post(f"{T}/packages/{pid}/review", json=OK, headers=auth(w["owner"]))
    rid = client.post(f"{T}/packages/{pid}/run", headers=auth(w["owner"])).json()["result_id"]
    assert client.post(f"{T}/results/{rid}/decide", json={"release": True}, headers=auth(w["req"])).status_code == 403
    assert client.get(f"{T}/results/{rid}", headers=auth(w["req"])).status_code == 404
    assert view(client, pid, w["req"])["results"] == []


def test_requester_cannot_tell_that_it_ran(client, db, world):  # noqa: F811
    """The whole answer stays the same after a run: no moved date, no step, no history line."""
    w = world
    pid = send(client, w, make_dataset(client, w))
    client.post(f"{T}/packages/{pid}/review", json=OK, headers=auth(w["owner"]))
    before = view(client, pid, w["req"]), client.get(f"{T}/packages", headers=auth(w["req"])).json()
    assert client.post(f"{T}/packages/{pid}/run", headers=auth(w["owner"])).status_code == 200
    assert (view(client, pid, w["req"]), client.get(f"{T}/packages", headers=auth(w["req"])).json()) == before


def test_blocked_run_is_explained_to_admins_only(client, db, world):  # noqa: F811
    w = world
    w["fake"].table = {"columns": ["site", "n", "auc"], "rows": [["patient\n17", 50, 0.5]]}
    pid = send(client, w, make_dataset(client, w))
    client.post(f"{T}/packages/{pid}/review", json=OK, headers=auth(w["owner"]))
    r = client.post(f"{T}/packages/{pid}/run", headers=auth(w["owner"])).json()
    assert r["status"] == "blocked" and "bad values" in r["violations"][0] and "patient" not in str(r)
    assert view(client, pid, w["req"])["results"] == [] and view(client, pid, w["owner"])["next_step"] == "run"


@pytest.mark.parametrize("how", ["withdraw", "close", "reject", "expire", "ban", "archive_group", "result_rejected"])
def test_code_and_rows_go_however_it_ends(client, db, world, how):  # noqa: F811
    w = world
    pid = send(client, w, make_dataset(client, w))
    if how == "reject":
        client.post(f"{T}/packages/{pid}/review", json={"approve": False, "note": "No."}, headers=auth(w["owner"]))
    else:
        client.post(f"{T}/packages/{pid}/review", json=OK, headers=auth(w["owner"]))
        rid = client.post(f"{T}/packages/{pid}/run", headers=auth(w["owner"])).json()["result_id"]
    if how in ("withdraw", "close"):
        client.post(f"{T}/packages/{pid}/withdraw", headers=auth(w["req"] if how == "withdraw" else w["owner"]))
    elif how == "result_rejected":
        client.post(f"{T}/results/{rid}/decide", json={"release": False}, headers=auth(w["owner"]))
    elif how == "expire":
        db.get(AnalysisPackage, pid).expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
        assert client.post(f"{T}/results/{rid}/decide", json={"release": True}, headers=auth(w["owner"])).status_code == 409
        assert api.expire_due(db) == 1
    elif how == "ban":
        events.publish(db, "user.banned", {"user_id": w["req"].id})
    elif how == "archive_group":
        events.publish(db, "group.archived", {"group_id": w["g"].id})
    db.commit()
    assert not store.has_archive(pid) and "north" not in str(db.execute(text("SELECT rows FROM travelinganalysis_results")).fetchall())
    v = view(client, pid, w["owner"])
    assert v["status"] == {"withdraw": "withdrawn", "close": "closed", "reject": "rejected", "expire": "expired",
                           "ban": "closed", "archive_group": "closed", "result_rejected": "result_rejected"}[how]
    assert v["waiting_for"] is None and client.post(f"{T}/packages/{pid}/run", headers=auth(w["owner"])).status_code == 409


def test_repeated_results_from_one_dataset_are_capped(client, db, world, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AGORA_TA_MAX_RELEASES", "2")
    did = make_dataset(client, world)
    assert [released(client, world, did)[1].status_code for _ in range(3)] == [200, 200, 409]
    assert released(client, world, make_dataset(client, world, title="Another"))[1].status_code == 200


def test_datasets_shown_only_as_far_as_the_group_wants(client, db, world):  # noqa: F811
    w = world
    did, hidden = make_dataset(client, w), make_dataset(client, w, listed=False, title="Internal")
    r = client.get(f"{T}/datasets?group_id={w['g'].id}", headers=auth(w["req"]))
    assert [d["dataset_id"] for d in r.json()] == [did] and "secret-rows" not in r.text and "files" not in r.json()[0]
    assert client.get(f"{T}/datasets", headers=auth(w["req"])).json() == []  # a private group is not advertised
    w["g"].meta = {"visibility": "public"}
    db.commit()
    assert len(client.get(f"{T}/datasets", headers=auth(w["req"])).json()) == 1
    member = client.get(f"{T}/datasets", headers=auth(w["member"]))
    assert len(member.json()) == 2 and "secret-rows" not in member.text
    assert "secret-rows" in client.get(f"{T}/datasets", headers=auth(w["owner"])).text
    body = {"owner_group_id": w["g"].id, "title": "x", "code_sha256": SHA, "manifest": MANIFEST, "data_ref": hidden}
    assert client.post(f"{T}/packages", json=body, headers=auth(w["req"])).status_code == 404
    for u, want in ((w["member"], 403), (w["req"], 404)):
        for m, path in (("put", ""), ("delete", ""), ("post", "/files?name=a.csv"), ("delete", "/files?name=a.csv")):
            kw = {"json": {"title": "x"}} if m == "put" else {"content": b"x"} if m == "post" else {}
            assert getattr(client, m)(f"{T}/datasets/{did}{path}", headers=auth(u), **kw).status_code == want


def test_dataset_files(client, db, world, tmp_path):  # noqa: F811
    w = world
    did = make_dataset(client, w)
    root = tmp_path / "data" / w["g"].id / did
    f = root / "secret-rows.csv"
    assert f.stat().st_mode & 0o077 == 0 and root.stat().st_mode & 0o077 == 0
    for bad in ("../x", "a/b", ".hidden", "x y"):
        assert client.post(f"{T}/datasets/{did}/files", params={"name": bad}, content=b"x",
                           headers=auth(w["owner"])).status_code == 400
    assert store.load_dataset(w["g"].id, did) == {"secret-rows.csv": b"x,y\n1,2\n"}
    assert client.delete(f"{T}/datasets/{did}/files?name=secret-rows.csv", headers=auth(w["owner"])).json()["files"] == []
    assert client.delete(f"{T}/datasets/{did}", headers=auth(w["owner"])).json() == {"deleted": True} and not root.exists()


def test_block_is_never_named_and_archived_group_refused(client, db, world):  # noqa: F811
    w = world
    did = make_dataset(client, w)
    mod.block(db, w["owner"].id, w["req"].id)
    db.commit()
    body = {"owner_group_id": w["g"].id, "title": "x", "code_sha256": SHA, "manifest": MANIFEST, "data_ref": did}
    r = client.post(f"{T}/packages", json=body, headers=auth(w["req"]))
    assert r.status_code == 409 and "block" not in r.text.lower()
    w["g"].status = "archived"
    db.commit()
    assert client.post(f"{T}/packages", json=body, headers=auth(w["req"])).status_code == 404


def test_export_kill_switch_stops_a_release(client, db, world, monkeypatch):  # noqa: F811
    from .test_container_runner import _record_switch

    pid = send(client, world, make_dataset(client, world))
    client.post(f"{T}/packages/{pid}/review", json=OK, headers=auth(world["owner"]))
    rid = client.post(f"{T}/packages/{pid}/run", headers=auth(world["owner"])).json()["result_id"]
    _record_switch(monkeypatch, on=False)
    import sys

    monkeypatch.setattr(sys.modules["agora.modules.tripwire.api"], "switch_on", lambda d, n: n == "exports")
    assert client.post(f"{T}/results/{rid}/decide", json={"release": True}, headers=auth(world["owner"])).status_code == 503


def test_not_available_outside_dev(client, db, world, monkeypatch):  # noqa: F811
    from agora.core import config

    did = make_dataset(client, world)
    runner.set_runner(None)
    monkeypatch.setattr(config, "get_settings", lambda: config.Settings(env="production"))
    i = client.get(f"{T}/info", headers=auth(world["req"])).json()
    assert i["available"] is False and "does not have one yet" in i["text"] and not i["stand_in"]
    body = {"owner_group_id": world["g"].id, "title": "x", "code_sha256": SHA, "manifest": MANIFEST, "data_ref": did}
    assert client.post(f"{T}/packages", json=body, headers=auth(world["req"])).status_code == 503
    monkeypatch.setenv("AGORA_NEUTRALGROUND_PROVIDER", "container")
    runner.set_runner(None)
    assert client.get(f"{T}/info", headers=auth(world["req"])).json()["available"] is True
    monkeypatch.delenv("AGORA_TA_DATA_DIR")
    assert client.get(f"{T}/info", headers=auth(world["req"])).json()["available"] is False  # never in a temp folder


def test_only_languages_that_really_run(client, db, world, monkeypatch):  # noqa: F811
    did = make_dataset(client, world)
    runner.set_runner(runner.ContainerRunner())
    body = {"owner_group_id": world["g"].id, "title": "x", "code_sha256": SHA, "data_ref": did,
            "manifest": {**MANIFEST, "language": "r"}}
    r = client.post(f"{T}/packages", json=body, headers=auth(world["req"]))
    assert r.status_code == 400 and "python" in r.text


def test_sweep_deletes_code_nobody_needs(client, db, world):  # noqa: F811
    pid = send(client, world, make_dataset(client, world))
    store._write(store.archive_path("leftover"), b"x")
    assert api.sweep_code(db) == 1 and store.has_archive(pid) and not store.has_archive("leftover")


def test_export_and_deletion(client, db, world):  # noqa: F811
    w = world
    did = make_dataset(client, w)
    done, _ = released(client, w, did)
    open_one = send(client, w, did)
    ex = api.export_user_data(db, w["req"].id)
    assert {p["package_id"] for p in ex["sent"]} == {done, open_one} and [p["result"] for p in ex["sent"] if p["result"]]
    assert api.export_user_data(db, w["owner"].id)["datasets_created"] and api.export_user_data(db, w["owner"].id)["decided_for_a_group"]
    events.publish(db, "user.deleted", {"user_id": w["req"].id})
    events.publish(db, "user.deleted", {"user_id": w["owner"].id})
    db.commit()
    for t in ("packages", "results", "audit", "datasets"):
        dump = str(db.execute(text(f"SELECT * FROM travelinganalysis_{t}")).fetchall())
        assert w["req"].id not in dump and w["owner"].id not in dump, t
    assert not store.has_archive(open_one) and db.get(AnalysisPackage, open_one).status == "closed"


def test_seal_module_off(client, db, world, monkeypatch):  # noqa: F811
    from fastapi import HTTPException

    from agora.modules.seal import api as seal_api

    def off(*a, **k):
        raise HTTPException(status_code=403)

    monkeypatch.setattr(seal_api, "seal_hash", off)
    monkeypatch.setattr(seal_api, "seal_payload", off)
    _pid, r = released(client, world, make_dataset(client, world))
    assert r.json()["status"] == "released" and r.json()["seal_id"] is None and r.json()["sha256"]


def test_group_with_a_stranger_id_is_not_found(client, db, world, make_user):  # noqa: F811
    a = make_user()
    g = create_group(db, "Elsewhere", a.id)
    db.commit()
    did = make_dataset(client, world)
    body = {"owner_group_id": g.id, "title": "x", "code_sha256": SHA, "manifest": MANIFEST, "data_ref": did}
    assert client.post(f"{T}/packages", json=body, headers=auth(world["req"])).status_code == 404  # not that group's data
