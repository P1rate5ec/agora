import hashlib

import pytest
from fastapi import HTTPException

from agora.core.groups import create_group
from agora.modules.seal import api as seal_api
from agora.modules.travelinganalysis import api, policy, runner, service
from tests.conftest import auth

from .test_container_runner import tgz

CODE = tgz({"score.py": b"print(1)"})
SHA = hashlib.sha256(CODE).hexdigest()
MANIFEST = {"language": "python", "entrypoint": "score.py",
            "output_schema": {"columns": [{"name": "site", "type": "category"}, {"name": "n", "type": "count"},
                                          {"name": "auc", "type": "float"}],
                              "max_rows": 10, "max_columns": 3, "max_bytes": 4096}}

OK = {"approve": True, "code_sha256": SHA}


@pytest.fixture
def world(db, make_user, tmp_path, monkeypatch):
    monkeypatch.setenv("AGORA_TA_PACKAGE_DIR", str(tmp_path / "packages"))
    monkeypatch.setenv("AGORA_TA_DATA_DIR", str(tmp_path / "data"))
    fake = runner.FakeRunner(table={"columns": ["site", "n", "auc"],
                                    "rows": [["north", 120, 0.81], ["south", 3, 0.99]]})
    runner.set_runner(fake)
    req, owner, member, outsider = make_user("Req"), make_user("Owner"), make_user("M"), make_user("X")
    g = create_group(db, "Hospital lab", owner.id, [member.id])
    db.commit()
    yield {"req": req, "owner": owner, "member": member, "outsider": outsider, "g": g, "fake": fake}
    runner.set_runner(None)


def test_manifest_validation():
    assert policy.validate_manifest(MANIFEST)[1] == []
    bad = {**MANIFEST, "language": "bash", "entrypoint": "../etc/passwd"}
    assert len(policy.validate_manifest(bad)[1]) == 2
    text = {**MANIFEST, "output_schema": {**MANIFEST["output_schema"],
                                          "columns": [{"name": "notes", "type": "text"}]}}
    assert any("free-text" in x for x in policy.validate_manifest(text)[1])
    assert policy.validate_manifest({**text, "allow_free_text": True})[1] == []
    huge = {**MANIFEST, "output_schema": {**MANIFEST["output_schema"], "max_rows": 10**6}}
    assert policy.validate_manifest(huge)[1]


def test_enforce():
    m, _ = policy.validate_manifest(MANIFEST)
    _cols, rows, sup, v = policy.enforce(m, 10, {"columns": ["site", "n", "auc"], "rows": [["a", 4, 0.5], ["b", 40, 0.7]]})
    assert v == [] and rows == [["a", None, None], ["b", 40, 0.7]] and sup == 2
    assert policy.enforce(m, 10, {"columns": ["site", "n"], "rows": []})[3]
    assert policy.enforce(m, 10, {"columns": ["site", "n", "auc"], "rows": [["x" * 100, 50, 0.1]]})[3]
    assert policy.enforce(m, 10, {"columns": ["site", "n", "auc"], "rows": [["a", 50, 0.1]] * 11})[3]
    small = {**m, "output_schema": {**m["output_schema"], "max_bytes": 20}}
    assert policy.enforce(small, 10, {"columns": ["site", "n", "auc"], "rows": [["a", 50, 0.1]]})[3]


def test_full_flow(db, world):
    w = world
    p = api.submit_package(db, w["req"].id, w["g"].id, "Validate my score", SHA, MANIFEST, "heldout-2025")
    assert p["status"] == "submitted" and seal_api.verify_hash(db, p["seal_id"], SHA)
    pid = p["package_id"]
    with pytest.raises(HTTPException):  # requester cannot approve or run
        service.review(db, pid, w["req"].id, True)
    with pytest.raises(HTTPException):  # plain member cannot approve
        service.review(db, pid, w["member"].id, True)
    with pytest.raises(HTTPException):
        service.review(db, pid, w["owner"].id, True, min_count=2)  # below floor
    with pytest.raises(HTTPException):
        service.run(db, pid, w["owner"].id)  # not approved yet
    with pytest.raises(HTTPException):
        service.review(db, pid, w["owner"].id, True, code_sha256=SHA)  # nothing to read yet
    service.upload_archive(db, pid, w["req"].id, CODE)
    with pytest.raises(HTTPException):
        service.review(db, pid, w["owner"].id, True, code_sha256="e" * 64)  # not the code that is here
    service.review(db, pid, w["owner"].id, True, "ok", min_count=10, code_sha256=SHA)
    res = service.run(db, pid, w["owner"].id)
    assert res.status == "pending" and res.rows == [["north", 120, 0.81], ["south", None, None]]
    # requester cannot see unreleased rows
    st = api.package_status(db, pid)
    assert st["results"] == [] and st["status"] == "approved" and api.released_result(db, pid) is None
    service.decide_result(db, res.id, w["owner"].id, True)
    out = api.released_result(db, pid)
    assert out["rows"][0] == ["north", 120, 0.81] and seal_api.get_seal(db, out["seal_id"])["kind"] == \
        "travelinganalysis.result"


def test_blocked_result_can_rerun(db, world):
    w = world
    w["fake"].table = {"columns": ["site", "n", "auc", "leak"], "rows": [["a", 50, 0.1, "patient X"]]}
    pid = api.submit_package(db, w["req"].id, w["g"].id, "t", SHA, MANIFEST)["package_id"]
    service.upload_archive(db, pid, w["req"].id, CODE)
    service.review(db, pid, w["owner"].id, True, code_sha256=SHA)
    res = service.run(db, pid, w["owner"].id)
    assert res.status == "blocked" and res.rows is None
    with pytest.raises(HTTPException):
        service.decide_result(db, res.id, w["owner"].id, True)
    w["fake"].table = {"columns": ["site", "n", "auc"], "rows": [["a", 50, 0.1]]}
    assert service.run(db, pid, w["owner"].id).status == "pending"


def test_routes(client, db, world):
    w = world
    r = client.post("/v1/travelinganalysis/packages", headers=auth(w["req"]),
                    json={"owner_group_id": w["g"].id, "title": "t", "code_sha256": SHA, "manifest": MANIFEST,
                          "data_ref": "folder"})
    assert r.status_code == 200, r.text
    pid = r.json()["package_id"]
    assert client.post(f"/v1/travelinganalysis/packages/{pid}/archive", content=CODE,
                       headers=auth(w["req"])).status_code == 200
    assert client.get(f"/v1/travelinganalysis/packages/{pid}", headers=auth(w["outsider"])).status_code == 404
    assert client.post(f"/v1/travelinganalysis/packages/{pid}/review", json=OK, headers=auth(w["member"])).status_code == 403
    assert client.post(f"/v1/travelinganalysis/packages/{pid}/review", json=OK, headers=auth(w["owner"])).status_code == 200
    assert client.post(f"/v1/travelinganalysis/packages/{pid}/run", headers=auth(w["req"])).status_code == 403
    res = client.post(f"/v1/travelinganalysis/packages/{pid}/run", headers=auth(w["owner"])).json()
    rid = res["result_id"]
    assert client.get(f"/v1/travelinganalysis/results/{rid}", headers=auth(w["req"])).status_code == 404
    assert client.get(f"/v1/travelinganalysis/results/{rid}", headers=auth(w["outsider"])).status_code == 404
    assert client.post(f"/v1/travelinganalysis/results/{rid}/decide", json={"release": True},
                       headers=auth(w["owner"])).json()["status"] == "released"
    assert client.get(f"/v1/travelinganalysis/results/{rid}", headers=auth(w["req"])).json()["rows"]
    log = client.get(f"/v1/travelinganalysis/packages/{pid}/audit", headers=auth(w["req"])).json()
    assert [a["action"] for a in log] == ["submitted", "archive_uploaded", "approved", "result_released"]
    bad = client.post("/v1/travelinganalysis/packages", headers=auth(w["req"]),
                      json={"owner_group_id": w["g"].id, "title": "t", "code_sha256": SHA, "data_ref": "folder",
                            "manifest": {**MANIFEST, "language": "cobol"}})
    assert bad.status_code == 400
