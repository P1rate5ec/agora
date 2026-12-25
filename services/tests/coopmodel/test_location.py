"""Training locations: real features or a plain "not set up"; never a pretended job."""
import types

import pytest

from agora.core import groups
from agora.core.config import get_settings
from agora.modules.coopmodel import location
from tests.coopmodel.conftest import sha


@pytest.fixture
def two(coop):
    """Two groups with data; no training location is replaced."""
    coop.found().join(1)
    coop.add_data(0)
    coop.add_data(1)
    return coop


@pytest.fixture
def production(monkeypatch):
    real = get_settings()
    fake = types.SimpleNamespace(**{**real.model_dump(), "is_production": True})
    monkeypatch.setattr(location, "get_settings", lambda: fake)
    return fake


def _ready(coop, i=0):
    return {o["kind"]: o for o in coop.get(i, f"/coops/{coop.id}/locations")}


def test_nothing_is_set_up_by_default(two):
    assert isinstance(location.get_location("workspace"), location.WorkspaceLocation)
    o = _ready(two)["workspace"]
    assert o["ready"] is False and o["reason"].startswith("No training location is set up")
    r = two.propose(0, "start_round", 409)
    assert r["detail"].startswith("No training location is set up")
    assert two.get(0, f"/coops/{two.id}/decisions")[0]["action"] != "start_round"  # not even a vote


def test_the_stand_in_cannot_exist_in_production(production, db):
    with pytest.raises(RuntimeError):
        location.set_location(location.FakeTrainingLocation())
    assert location._override is None
    location._override = location.FakeTrainingLocation()  # forced in some other way: still refused at use
    try:
        r = location.readiness(db, "workspace", None)
        assert not r.ready and "never used in production" in r.reason
    finally:
        location._override = None


def _workspace(monkeypatch, group_id, **over):
    from agora.modules.workspaces import api as ws

    row = {"id": "ws1", "state": "active", "provider": "vultr", **over}
    monkeypatch.setattr(ws, "workspace_for_group", lambda _db, gid: dict(row) if gid == group_id else None)


def test_a_round_on_a_groups_server(two, monkeypatch):
    _workspace(monkeypatch, two.groups[0].id)
    assert _ready(two)["workspace"]["ready"] is True and _ready(two, 1)["workspace"]["ready"] is False
    two.propose(1, "start_round", 409, location={"kind": "workspace", "ref": two.groups[0].id})
    rid = two.round(0)
    r = two.get(0, f"/coops/{two.id}/rounds")[0]
    assert r["job_ref"] == "ws1" and r["location"] == {"kind": "workspace", "ref": "", "host_group_id": two.groups[0].id,
                                                       "simulated": False}
    out = two.post(0, f"/rounds/{rid}/complete", {"model_sha256": sha("m"), "note": "ran it"}, 201).json()
    assert out["version"] is None  # Agora cannot see that server: the other group checks


@pytest.mark.parametrize("over", [{"state": "paused"}, {"state": "provisioning"}, {"provider": "fake"}])
def test_a_server_that_cannot_be_used_in_production(two, monkeypatch, production, over):
    _workspace(monkeypatch, two.groups[0].id, **over)
    assert _ready(two)["workspace"]["ready"] is False


def test_the_server_must_still_run_when_the_vote_passes(two, monkeypatch):
    _workspace(monkeypatch, two.groups[0].id)
    p = two.propose(0, "start_round")
    _workspace(monkeypatch, two.groups[0].id, state="paused")
    assert "not running" in two.cast(p, {0: "yes", 1: "yes"}).outcome


def test_neutral_ground_end_to_end(two, db):
    """The real module with its in-memory provider: the round opens a session, and only an output both groups signed
    off finishes it."""
    from agora.modules.neutralground import api as ng

    o = _ready(two)["neutral_ground"]
    assert o["ready"] and o["simulated"]
    rid = two.decide(0, "start_round", location={"kind": "neutral_ground"})["round_id"]
    r = two.get(0, f"/coops/{two.id}/rounds")[0]
    sid = r["job_ref"]
    assert ng.session_status(db, sid)["status"] == "proposed" and r["location"]["simulated"] is True
    body = {"model_sha256": sha("m")}
    two.post(0, f"/rounds/{rid}/complete", body, 409)
    ng.accept_session(db, sid, two.users[1].id)
    e = ng.request_export(db, sid, two.users[0].id, "model.bin", sha("m"), "the model")
    ng.sign_export(db, e["export_id"], two.users[0].id)
    two.post(0, f"/rounds/{rid}/complete", body, 409)  # one signature is not enough
    ng.sign_export(db, e["export_id"], two.users[1].id)
    two.post(0, f"/rounds/{rid}/complete", {"model_sha256": sha("another")}, 409)
    v = two.post(1, f"/rounds/{rid}/complete", body, 201).json()["version"]
    assert v["evidence"]["kind"] == "neutral_ground" and v["evidence"]["simulated"] is True
    assert sorted(v["evidence"]["signed_by_groups"]) == sorted(g.id for g in two.groups[:2])


def test_neutral_ground_needs_exactly_the_two_groups(two, db, production):
    assert "stand-in" in _ready(two)["neutral_ground"]["reason"]
    two.join(2)
    two.add_data(2)
    assert "exactly two groups" in _ready(two)["neutral_ground"]["reason"]
    groups.membership(db, two.groups[0].id, two.users[0].id).role = "member"
    assert "exactly two groups" in _ready(two)["neutral_ground"]["reason"]


def test_a_lab_job_is_proof(two, monkeypatch):
    from agora.modules.ftlabs import api as ft

    e = {"id": "eng", "group_id": two.groups[0].id, "status": "agreed", "jobs": []}
    monkeypatch.setattr(ft, "engagement_summary", lambda _db, i: dict(e) if i == "eng" else None)
    assert _ready(two)["ftlab"]["ready"] is False
    two.propose(1, "start_round", 409, location={"kind": "ftlab", "ref": "eng"})  # another group's engagement
    rid = two.decide(0, "start_round", location={"kind": "ftlab", "ref": "eng"})["round_id"]
    two.post(0, f"/rounds/{rid}/complete", {"model_sha256": sha("m")}, 409)
    e["jobs"] = [{"id": "job1", "result": {"weights_sha256": sha("m")}}]
    v = two.post(0, f"/rounds/{rid}/complete", {"model_sha256": sha("m")}, 201).json()["version"]
    assert v["evidence"] == {"kind": "ftlab", "engagement_id": "eng", "job_id": "job1", "simulated": True}


def test_a_feature_that_is_off_is_not_a_location(two, monkeypatch):
    monkeypatch.setenv("AGORA_FEATURE_WORKSPACES", "off")
    monkeypatch.setenv("AGORA_FEATURE_NEUTRALGROUND", "off")
    got = _ready(two)
    assert not got["workspace"]["ready"] and not got["neutral_ground"]["ready"]
    assert "not switched on" in got["neutral_ground"]["reason"]


def test_unknown_places_are_refused(two):
    two.propose(0, "start_round", 400, location={"kind": "my laptop"})
    two.propose(0, "start_round", 400, location="here")
    two.post(0, "/coops", {"group_id": two.groups[0].id, "name": "x", "training_location": {"kind": "moon"}}, 400)
