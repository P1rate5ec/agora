"""Stops, withdrawals, crashes and damaged files at the worst moment."""
import json
import os
import struct
import time
from datetime import timedelta

import pytest
from sqlalchemy import update

from agora.core.groups import add_member, remove_member
from agora.core.ids import utcnow
from agora.modules.ftlabs import jobs, sources, training
from agora.modules.ftlabs.datasets import DatasetStore
from agora.modules.ftlabs.models import DataSource, TrainingJob
from agora.modules.ftlabs.storage import LocalArtifactStore, practice_weights, safetensors_ok
from agora.modules.ftlabs.training import Run
from agora.modules.ftlabs.training_torch import TorchTrainingBackend, write_json
from tests.conftest import auth
from tests.ftlabs.test_isolation import Launcher, _ready, _send, real  # noqa: F401 - fixture


def test_permission_withdrawn_while_the_result_is_measured(w, db, monkeypatch):
    w.agreed()
    w.train()
    w.work()
    measure = training.collect_files

    def meanwhile(*a):
        out = measure(*a)
        w.ok(w.post(f"/sources/{w.src['id']}/withdraw"))
        return out

    monkeypatch.setattr(training, "collect_files", meanwhile)
    assert w.finish()["cancelled"] == 1
    d = w.detail()
    assert d["jobs"][0]["status"] == "cancelled" and d["status"] == "agreed" and d["ready_to_accept"] == []


def test_a_waiting_run_does_not_start_on_unconfirmed_data(w, db):
    helper = w.make_user("Helper")
    add_member(db, w.group.id, helper.id)
    db.commit()
    w.agreed()
    w.ok(w.post(f"/sources/{w.src['id']}/withdraw"))
    theirs = w.ok(w.post(f"/engagements/{w.eid}/sources", {"descriptor": {"name": "x"}, "licence": "own-work",
                                                          "consent_basis": "mine"}, auth(helper)))
    w.train()
    remove_member(db, w.group.id, helper.id)
    db.commit()
    assert db.get(DataSource, theirs["id"]).status == "needs_confirm"
    out = w.work()
    assert out["started"] == 0 and out["failed"] == 1
    assert "confirm" in w.detail()["jobs"][0]["failure"]


def test_a_slow_worker_does_not_finish_a_run_another_one_took_over(w, db, monkeypatch):
    w.agreed()
    w.train()
    w.work()
    measure = training.collect_files

    def slow(*a):
        db.execute(update(TrainingJob).values(lease_owner="other", lease_until=utcnow() + timedelta(minutes=5)))
        db.commit()
        return measure(*a)

    monkeypatch.setattr(training, "collect_files", slow)
    w.finish()
    j = db.query(TrainingJob).one()
    db.refresh(j)
    assert j.status == "running" and j.lease_owner == "other"
    assert "training_done" not in [h["kind"] for h in w.detail()["history"]]


def _run(attempt=1):
    return Run("job1", "eng1", attempt, {"base_model": "tiny-gpt2"}, ({"source_id": "s1", "sha256": "0" * 64},))


def test_a_restarted_worker_follows_the_runner_it_already_launched(tmp_path):
    launcher = Launcher()
    b = TorchTrainingBackend(LocalArtifactStore(tmp_path / "a"), DatasetStore(tmp_path / "d"), launcher=launcher)
    ref = b.start(_run())
    assert b.start(_run()) == ref and len(launcher.jobs) == 1
    second = b.start(_run(2))
    assert second != ref and len(launcher.jobs) == 2
    assert (tmp_path / "a" / "runs" / ref / "cancel").exists()  # the first one may still be alive
    assert not (tmp_path / "a" / "runs" / second / "cancel").exists()


def test_a_stopped_runner_that_went_silent_leaves_no_model(w, real):  # noqa: F811
    _ready(w)
    w.ok(_send(w))
    w.train()
    w.work()
    real.store.put(real.launcher.job["output"] + "/adapter_model.safetensors", practice_weights("half"))
    w.ok(w.post(f"/sources/{w.src['id']}/withdraw"))
    write_json(real.launcher.folder / "status.json", {"state": "running", "beat": time.time() - 3600})
    w.work()
    assert w.detail()["jobs"][0]["status"] == "cancelled" and real.store.list(f"models/{w.eid}") == []


def _file(header, body=b""):
    raw = header if isinstance(header, bytes) else json.dumps(header).encode()
    return struct.pack("<Q", len(raw)) + raw + body


T = {"dtype": "F32", "shape": [2], "data_offsets": [0, 8]}


@pytest.mark.parametrize("data", [
    b"", b"\x01", b"\xff" * 64, _file(b"not json"), _file(b"[]"), _file(b"[" * 50_000), _file({}), _file({"a": T}),
    _file({"a": T}, b"\0" * 7), _file({"a": T}, b"\0" * 9), _file({"a": {}}, b""), _file({"a": None}),
    _file({"a": {**T, "data_offsets": [4, 8]}}, b"\0" * 8), _file({"a": {**T, "data_offsets": [0, "8"]}}, b"\0" * 8),
    _file({"a": T, "b": T}, b"\0" * 8), _file({"a": {**T, "data_offsets": [8, 0]}}, b""),
])
def test_damaged_weight_files_are_noticed(data):
    assert not safetensors_ok(iter([data]), len(data))


def test_whole_weight_files_are_accepted_in_any_block_size():
    good = practice_weights("x")
    for n in (1, 7, 8, 9, len(good)):
        assert safetensors_ok((good[i:i + n] for i in range(0, len(good), n)), len(good))


def test_a_run_with_damaged_weights_fails(w, real):  # noqa: F811
    _ready(w)
    w.ok(_send(w))
    w.train()
    w.work()
    real.launcher.finish(real.store)
    real.store.put(real.launcher.job["output"] + "/adapter_model.safetensors", practice_weights("x")[:-3])
    assert w.work()["failed"] == 1
    assert w.detail()["jobs"][0]["status"] == "failed" and real.store.list(f"models/{w.eid}") == []


def test_every_file_of_the_model_is_checked_at_acceptance(w, real):  # noqa: F811
    _ready(w)
    w.ok(_send(w))
    w.train()
    w.work()
    out = real.launcher.job["output"]
    real.store.put(out + "/tokenizer.json", b"{}")
    real.launcher.finish(real.store)
    w.work()
    w.job = w.detail()["jobs"][0]
    real.store.put(out + "/tokenizer.json", b'{"x": 1}')
    assert "fingerprint" in w.accept().json()["detail"]
    real.store.put(out + "/tokenizer.json", b"{}")
    real.store.put(out + "/extra.py", b"x")
    assert w.accept().status_code == 409
    os.unlink(real.store.root / out / "extra.py")
    w.ok(w.accept())


def test_a_link_never_leads_to_another_groups_model(tmp_path):
    s = LocalArtifactStore(tmp_path)
    s.put("models/e1/j1/adapter_model.safetensors", b"secret")
    (tmp_path / "models" / "e2").mkdir()
    (tmp_path / "models" / "e2" / "j2").symlink_to(tmp_path / "models" / "e1" / "j1")
    (tmp_path / "models" / "e2" / "j3").mkdir()
    (tmp_path / "models" / "e2" / "j3" / "w.safetensors").symlink_to(tmp_path / "models/e1/j1/adapter_model.safetensors")
    for key in ("models/e2/j2/adapter_model.safetensors", "models/e2/j3/w.safetensors", "models/e2/../e1/j1/x", "/etc/passwd"):
        with pytest.raises(ValueError):
            s.size(key)
    assert s.list("models/e2/j3") == []


def test_too_large_a_file_is_refused_without_reading_it_all(w, real, monkeypatch):  # noqa: F811
    _ready(w)
    monkeypatch.setattr(sources, "MAX_FILE_BYTES", 10)
    assert _send(w, b"x" * 11).status_code == 400


def test_lease_is_longer_than_a_worker_pass():
    assert jobs.LEASE >= timedelta(minutes=5)
