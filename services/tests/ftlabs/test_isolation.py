"""The real backend's plumbing without torch: each engagement's data is its own, files are checked, nothing leaks."""
from __future__ import annotations

import hashlib
import json
import sys
import time

import pytest

from agora.modules.ftlabs import basemodels, training
from agora.modules.ftlabs.datasets import DataProblem, DatasetStore, load_manifest
from agora.modules.ftlabs.storage import LocalArtifactStore, practice_weights
from agora.modules.ftlabs.training_torch import TorchTrainingBackend, runner_env, write_json

TEXT = b"".join(b"example %d\n" % i for i in range(30))
SPEC = {"method": "lora", "params_b": 0.0001, "train_tokens_m": 0.001}


class Launcher:
    """Stands in for the training process: writes what the test wants into the run folder."""

    def __init__(self):
        self.jobs = []

    def __call__(self, folder):
        self.folder, self.job = folder, json.loads((folder / "job.json").read_text())
        self.jobs.append(self.job)

    def finish(self, store):
        store.put(self.job["output"] + "/adapter_model.safetensors", practice_weights("x"))
        write_json(self.folder / "status.json", {"state": "succeeded", "weights_file": "adapter_model.safetensors",
                                                 "metrics": {"steps": 3, "device": "cpu"}, "beat": time.time()})


@pytest.fixture
def real(tmp_path):
    launcher = Launcher()
    b = TorchTrainingBackend(LocalArtifactStore(tmp_path / "art"), DatasetStore(tmp_path / "data"), launcher=launcher)
    training.set_backend(b)
    return b


def _ready(w, **kw):
    w.request(base_model="tiny-gpt2", training_location="agora_managed")
    w.plan(plan_spec=SPEC, **kw)
    w.ok(w.agree())
    w.src = w.source(sha256=hashlib.sha256(TEXT).hexdigest())


def _send(w, data=TEXT, who=None):
    return w.client.post(f"/v1/ftlabs/engagements/{w.eid}/sources/{w.src['id']}/file", headers=who or w.member_h,
                         files={"file": ("../../evil.txt", data, "text/plain")})


def test_a_run_gets_only_its_own_registered_files(w, real, tmp_path):
    w.ok(w.client.patch(f"/v1/ftlabs/labs/{w.lab['id']}", json={"capacity": 5}, headers=w.admin_h))
    _ready(w)
    assert w.src["file_ready"] is False
    r = w.post(f"/engagements/{w.eid}/jobs", {}, w.staff)
    assert r.status_code == 409 and "maps" in r.json()["detail"]
    w.ok(_send(w))
    first, first_src = w.eid, w.src["id"]
    (tmp_path / "data" / first / "stray").mkdir()
    (tmp_path / "data" / first / "stray" / "data.txt").write_text("not registered")
    _ready(w)
    w.ok(_send(w))
    w.eid = first
    w.train()
    w.work()
    [f] = real.launcher.job["files"]
    assert f["path"] == str(tmp_path / "data" / first / first_src / "data.txt") and real.launcher.job["output"].startswith(f"models/{first}/")
    real.launcher.finish(real.store)
    assert w.work()["succeeded"] == 1
    page = w.get(f"/engagements/{first}")
    assert str(tmp_path) not in page.text and "device" not in page.text
    j = page.json()["jobs"][0]
    assert j["result"]["weights_sha256"] == hashlib.sha256(practice_weights("x")).hexdigest() and not j["practice"]
    w.job = j
    w.ok(w.accept())
    w.ok(w.post(f"/engagements/{first}/handover"))
    assert not (tmp_path / "data" / first).exists()  # the training data goes, the model stays until the group removes it
    assert real.store.list(f"models/{first}")
    w.ok(w.post(f"/engagements/{first}/remove-files"))
    assert not real.store.list(f"models/{first}") and not list((tmp_path / "art" / "runs").glob(f"{j['id']}*"))
    assert len(list((tmp_path / "data").iterdir())) == 1  # the other engagement's data is untouched


def test_file_must_be_the_registered_text(w, real):
    _ready(w)
    assert _send(w, b"something else\n").status_code == 409
    assert _send(w, b"").status_code == 400
    assert _send(w, who=w.staff).status_code == 403
    w.src = w.source()
    assert _send(w, b"\xff\xfe\x00").status_code == 400
    s = w.ok(_send(w))
    assert s["sha256"] == hashlib.sha256(TEXT).hexdigest() and s["descriptor"]["records"] == "30" and s["file_ready"]


def test_withdrawal_deletes_the_file(w, real, tmp_path):
    _ready(w)
    w.ok(_send(w))
    folder = tmp_path / "data" / w.eid / w.src["id"]
    assert folder.exists()
    w.ok(w.post(f"/sources/{w.src['id']}/withdraw"))
    assert not folder.exists()


def test_group_workspace_is_never_read_from_agoras_computer(w, real):
    w.request(base_model="tiny-gpt2")  # the default asks for the group's own workspace
    assert w.ok(w.get("/options"))["locations"] == ["agora_managed"]
    assert "not possible yet" in w.plan(expect=400)["detail"]


def test_unknown_models_and_methods_are_refused_early(w, real):
    w.request(base_model="some-model", training_location="agora_managed")
    assert "not installed" in w.plan(expect=400)["detail"]
    _ready_spec = {**SPEC, "method": "qlora"}
    w.plan(base_model="tiny-gpt2", plan_spec=_ready_spec)
    w.ok(w.agree())
    w.src = w.source()
    w.ok(_send(w))
    r = w.post(f"/engagements/{w.eid}/jobs", {}, w.staff)
    assert r.status_code == 409 and "method" in r.json()["detail"]


def test_dataset_store_refuses_odd_ids_and_links(tmp_path):
    s = DatasetStore(tmp_path / "data")
    for bad in ("../x", "a/b", "", ".", "..", "a" * 65, "x\0"):
        with pytest.raises(ValueError):
            s.folder("eng", bad) if bad else s.folder(bad)
        with pytest.raises(ValueError):
            s.folder(bad)
    s.put("eng1", "src1", TEXT)
    (tmp_path / "data" / "eng2").symlink_to(tmp_path / "data" / "eng1")
    with pytest.raises(ValueError):
        s.path("eng2", "src1")
    assert not s.exists("eng2", "src1") and s.exists("eng1", "src1")
    (tmp_path / "data" / "eng3" / "src").mkdir(parents=True)
    (tmp_path / "data" / "eng3" / "src" / "data.txt").symlink_to(tmp_path / "data" / "eng1" / "src1" / "data.txt")
    assert not s.exists("eng3", "src")


def test_manifest_is_checked_when_it_is_read(tmp_path):
    p = tmp_path / "data.txt"
    p.write_bytes(TEXT)
    good = hashlib.sha256(TEXT).hexdigest()
    train, held = load_manifest([{"path": str(p), "sha256": good}])
    assert len(train) == 27 and len(held) == 3 and not set(train) & set(held)
    for path, sha, code in ((p, "0" * 64, "data_changed"), (tmp_path / "no", good, "data_missing")):
        with pytest.raises(DataProblem) as err:
            load_manifest([{"path": str(path), "sha256": sha}])
        assert err.value.code == code


def test_a_silent_runner_counts_as_lost_and_cancel_reaches_it(w, real):
    _ready(w)
    w.ok(_send(w))
    job = w.train()
    w.work()
    folder = real.launcher.folder
    w.ok(w.post(f"/engagements/{w.eid}/jobs/{job['id']}/cancel"))
    w.work()
    assert (folder / "cancel").exists() and w.detail()["jobs"][0]["stopping"]
    write_json(folder / "status.json", {"state": "running", "beat": time.time() - 3600})
    assert w.work()["cancelled"] == 1 or w.detail()["jobs"][0]["status"] == "cancelled"


def test_the_runner_gets_no_secrets(monkeypatch):
    monkeypatch.setenv("AGORA_SECRETS_KEY", "s3cret")
    monkeypatch.setenv("STRIPE_API_KEY", "s3cret")
    env = runner_env()
    assert "s3cret" not in env.values() and env["HF_HUB_OFFLINE"] == "1"


def test_the_real_process_reports_missing_software_in_plain_words(w, tmp_path):
    """Starts the real runner process. Without torch installed it must end as a plain, readable failure."""
    try:
        import torch  # noqa: F401
    except ImportError:
        pass
    else:
        pytest.skip("torch is installed; see test_training_live.py")
    b = TorchTrainingBackend(LocalArtifactStore(tmp_path / "art"), DatasetStore(tmp_path / "data"))
    training.set_backend(b)
    _ready(w)
    w.ok(_send(w))
    w.train()
    w.work()
    for _ in range(120):
        if w.work()["failed"]:
            break
        time.sleep(0.5)
    j = w.detail()["jobs"][0]
    assert j["status"] == "failed" and "training software" in j["failure"], (j, sys.executable)


def test_base_model_list(tmp_path, monkeypatch):
    good, pickled = tmp_path / "good", tmp_path / "pickled"
    for d, f in ((good, "model.safetensors"), (pickled, "pytorch_model.bin")):
        d.mkdir()
        (d / "config.json").write_text("{}")
        (d / f).write_bytes(b"x")
    rows = [{"key": "good", "label": "Good 1B", "path": str(good), "licence": "apache-2.0", "params_b": 1},
            {"key": "pickled", "path": str(pickled), "licence": "mit"}, {"key": "nolicence", "path": str(good), "licence": ""},
            {"key": "relative", "path": "good", "licence": "mit"}, {"path": str(good)}]
    f = tmp_path / "models.json"
    f.write_text(json.dumps(rows))
    monkeypatch.setenv(basemodels.ENV, str(f))
    assert set(basemodels.installed()) == {"tiny-gpt2", "good"}
    assert str(tmp_path) not in json.dumps(basemodels.get("good").public())
    f.write_text("not json")
    assert set(basemodels.installed()) == {"tiny-gpt2"}
