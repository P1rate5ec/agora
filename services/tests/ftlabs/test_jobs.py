"""Training runs in the worker: leases, retries, limits, and a backend that misbehaves."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

import pytest
from sqlalchemy import update

from agora.core.ids import utcnow
from agora.modules.ftlabs import api, jobs, training
from agora.modules.ftlabs.models import TrainingJob
from agora.modules.ftlabs.storage import PracticeStore


@dataclass
class Scripted(training.FakeTrainingBackend):
    """Answers what the test says."""
    answer: training.Progress = field(default_factory=lambda: training.Progress("running", 10))
    starts: list = field(default_factory=list)
    cancelled: list = field(default_factory=list)
    practice: bool = True
    max_running: int = 1

    def start(self, run):
        self.starts.append(run)
        return f"ref-{run.attempt}"

    def poll(self, ref, run, now):
        return self.answer

    def cancel(self, ref):
        self.cancelled.append(ref)


@pytest.fixture
def backend():
    b = Scripted()
    training.set_backend(b)
    return b


def test_is_a_registered_worker_job():
    from agora.jobs import all_jobs

    [j] = [j for j in all_jobs() if j.name == "ftlabs.run_training"]
    assert j.available and j.interval == 60 and j.func is api.PERIODIC_JOBS[0][1]


def test_submitting_does_not_train_in_the_request(w, backend):
    w.agreed()
    assert w.train()["status"] == "queued" and backend.starts == []
    assert w.post(f"/engagements/{w.eid}/jobs", {}, w.staff).status_code == 409  # one at a time
    w.work()
    [run] = backend.starts
    assert run.engagement_id == w.eid and [s["source_id"] for s in run.sources] == [w.src["id"]]
    assert run.spec["base_model"] == "open-8b" and run.spec["params_b"] == 8  # the agreed plan


def test_the_agreed_model_cannot_be_swapped(w):
    w.agreed()
    r = w.post(f"/engagements/{w.eid}/jobs", {"spec": {"base_model": "another"}}, w.staff)
    assert r.status_code == 400 and "agreed" in r.json()["detail"]
    for bad in ({"epochs": "NaN"}, {"params_b": "inf"}, {"learning_rate": -1}, {"max_steps": 10**9}, {"max_hours": 0}):
        assert w.post(f"/engagements/{w.eid}/jobs", {"spec": bad}, w.staff).status_code == 400, bad


def test_a_leased_run_is_left_alone(w, db, backend):
    w.agreed()
    w.train()
    db.execute(update(TrainingJob).values(lease_owner="other", lease_until=utcnow() + timedelta(minutes=4)))
    db.commit()
    assert w.work()["started"] == 0 and backend.starts == []
    assert w.work(300)["started"] == 1  # the other worker is gone


def test_lost_runs_are_tried_again_then_reported(w, backend):
    w.agreed()
    w.train()
    w.work()
    backend.answer = training.Progress("failed", code="lost")
    t = 0
    for attempt in (2, 3):
        t += 1
        w.work(t)
        assert w.detail()["jobs"][0]["status"] == "queued"
        assert w.work(t)["started"] == 0  # waits a little
        t += 600
        w.work(t)
        assert w.detail()["jobs"][0]["attempts"] == attempt
    w.work(t + 1)
    j = w.detail()["jobs"][0]
    assert j["status"] == "failed" and "stopped responding" in j["failure"]
    assert w.detail()["status"] == "agreed"
    backend.answer = training.Progress("running", 5)
    assert w.ok(w.post(f"/engagements/{w.eid}/jobs/{j['id']}/retry", {}, w.staff))["status"] == "queued"


def test_a_problem_a_person_must_fix_is_not_repeated(w, backend):
    w.agreed()
    w.train()
    w.work()
    backend.answer = training.Progress("failed", code="data_changed")
    assert w.work(1)["failed"] == 1
    assert "fingerprint" in w.detail()["jobs"][0]["failure"] and len(backend.starts) == 1


def test_unknown_codes_never_reach_members(w, backend):
    w.agreed()
    w.train()
    w.work()
    backend.answer = training.Progress("failed", code="/srv/secret/path: boom")
    w.work(1)
    assert "/srv" not in w.get(f"/engagements/{w.eid}").text


def test_a_crash_while_starting_does_not_loop_for_ever(w, backend, monkeypatch):
    w.agreed()
    w.train()

    def boom(run):
        raise OSError("disk full at /srv/x")
    monkeypatch.setattr(backend, "start", boom)
    t = 0
    for _ in range(5):
        w.work(t)
        t += 900
    j = w.detail()["jobs"][0]
    assert j["status"] == "failed" and j["attempts"] == jobs.MAX_ATTEMPTS and "/srv" not in str(j)


def test_time_limit(w, backend):
    w.agreed()
    w.train({"max_hours": 1})
    w.work()
    assert w.work(3500)["running"] == 1
    assert w.work(3700)["failed"] == 1
    assert "time limit" in w.detail()["jobs"][0]["failure"] and backend.cancelled


def test_cancel_waiting_and_running(w, backend):
    w.agreed()
    first = w.train()
    assert w.ok(w.post(f"/engagements/{w.eid}/jobs/{first['id']}/cancel", {}, w.staff))["status"] == "cancelled"
    assert w.detail()["status"] == "agreed"
    second = w.train()
    w.work()
    assert w.ok(w.post(f"/engagements/{w.eid}/jobs/{second['id']}/cancel"))["stopping"]  # the group may stop it too
    w.work(5)
    assert backend.cancelled and w.detail()["jobs"][-1]["status"] == "cancelled"


def test_one_run_at_a_time_on_one_computer(w, backend):
    w.ok(w.client.patch(f"/v1/ftlabs/labs/{w.lab['id']}", json={"capacity": 5}, headers=w.admin_h))
    w.agreed()
    w.train()
    first = w.eid
    w.agreed()
    w.train()
    assert w.detail()["jobs"][0]["queue_position"] == 2
    w.work()
    assert len(backend.starts) == 1 and w.detail()["jobs"][0]["queue_position"] == 1
    backend.answer = training.Progress("succeeded", 100, weights_file=PracticeStore.NAMES[0])
    w.work(5)
    w.work(6)
    assert [r.engagement_id for r in backend.starts] == [first, w.eid]


def test_a_backend_cannot_claim_a_file_that_is_not_there(w, backend):
    w.agreed()
    w.train()
    w.work()
    backend.answer = training.Progress("succeeded", 100, metrics={"device": "/dev/x", "steps": 3}, weights_file="gone.safetensors")
    assert w.work(1)["failed"] == 1
    j = w.detail()["jobs"][0]
    assert j["status"] == "failed" and "fingerprint" in j["failure"]


def test_public_metrics_drop_everything_else():
    m = training.public_metrics({"steps": 3, "device": "cuda:0", "artifacts": {"a": "file:///x"}, "eval_loss_after": "x"})
    assert m == {"steps": 3}
