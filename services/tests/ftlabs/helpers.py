"""Shared steps: a lab with an expert, a group with an exam, and an engagement moved to a wanted stage."""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import update

from agora.core.groups import create_group
from agora.core.ids import utcnow
from agora.jobs import JOB_SESSION_KEY, JobContext
from agora.modules.ftlabs import jobs
from agora.modules.ftlabs.models import TrainingJob
from agora.modules.houseexam import service as he_service
from agora.modules.houseexam.runners import FakeRunner
from tests.conftest import auth

SPEC = {"method": "lora", "params_b": 8, "train_tokens_m": 20}
SOURCE = {"descriptor": {"name": "maps", "kind": "cryo-em"}, "licence": "own-work", "consent_basis": "lab-generated"}


class World(SimpleNamespace):
    def post(self, path, body=None, who=None):
        return self.client.post(f"/v1/ftlabs{path}", json=body or {}, headers=who or self.member_h)

    def get(self, path, who=None):
        return self.client.get(f"/v1/ftlabs{path}", headers=who or self.member_h)

    def ok(self, r):
        assert r.status_code == 200, r.text
        return r.json()

    def detail(self, who=None):
        return self.ok(self.get(f"/engagements/{self.eid}", who))

    # ---- exam
    def make_exam(self):
        c, h = self.client, self.member_h
        exam = c.post("/v1/houseexam/exams", json={"group_id": self.group.id, "title": "Acceptance"}, headers=h).json()
        self.exam = exam
        self.add_question("2+2", "4")
        return exam

    def add_question(self, q, a):
        c, h, x = self.client, self.member_h, self.exam["id"]
        item = c.post(f"/v1/houseexam/exams/{x}/items", json={"question": q, "reference": a, "kind": "numeric"}, headers=h).json()
        c.post(f"/v1/houseexam/exams/{x}/items/{item['id']}/review", json={"approve": True}, headers=h)

    def run_exam(self, answer="4", label="", exam_id=None):
        he_service.set_runner_override("fake", FakeRunner(default=answer))
        try:
            return self.client.post(f"/v1/houseexam/exams/{exam_id or self.exam['id']}/runs", headers=self.member_h, json={
                "provider": "fake", "consent_providers": ["fake"], "model_label": label}).json()
        finally:
            he_service.set_runner_override("fake", None)

    # ---- engagement
    def request(self, **kw):
        body = {"group_id": self.group.id, "goal": "Better cryo-EM QA", "base_model": "open-8b", **kw}
        e = self.ok(self.post(f"/labs/{self.lab['id']}/engagements", body))
        self.eid = e["id"]
        return e

    def plan(self, expect=200, **kw):
        body = {"acceptance_mode": "manual", "plan_spec": SPEC, **kw}
        r = self.post(f"/engagements/{self.eid}/scope", body, self.staff)
        assert r.status_code == expect, r.text
        return r.json()

    def exam_plan(self, **kw):
        if not getattr(self, "exam", None):
            self.make_exam()
        self.run_exam("5", "baseline")
        return self.plan(acceptance_mode="exam", acceptance_exam_id=self.exam["id"], acceptance_threshold=0.9, **kw)

    def agree(self, who=None):
        sha = self.detail()["terms"]["sha256"]
        return self.post(f"/engagements/{self.eid}/agree", {"terms_sha256": sha}, who)

    def source(self, **kw):
        return self.ok(self.post(f"/engagements/{self.eid}/sources", {**SOURCE, **kw}))

    def agreed(self, exam=False, **kw):
        self.request()
        (self.exam_plan if exam else self.plan)(**kw)
        self.ok(self.agree())
        self.src = self.source()

    def train(self, spec=None):
        return self.ok(self.post(f"/engagements/{self.eid}/jobs", {"spec": spec or {}}, self.staff))

    def work(self, seconds=0):
        """One pass of the worker, `seconds` from now. Like the real one it commits its claim before slow work, so a
        member's request in between waits for nothing."""
        self.db.info[JOB_SESSION_KEY] = JobContext("ftlabs.train")
        try:
            out = jobs.run_due(self.db, now=utcnow() + timedelta(seconds=seconds))
        finally:
            del self.db.info[JOB_SESSION_KEY]
        self.db.commit()
        return out

    def finish(self):
        """The running practice job reaches its end now (its start is moved back)."""
        self.db.execute(update(TrainingJob).where(TrainingJob.status == "running").values(
            started_at=utcnow() - timedelta(seconds=200)))
        self.db.commit()
        return self.work()

    def trained(self, exam=False, **kw):
        self.agreed(exam, **kw)
        job = self.train()
        self.work()
        self.finish()
        self.job = next(j for j in self.detail()["jobs"] if j["id"] == job["id"])
        assert self.job["status"] == "succeeded", self.job
        return self.job

    def link(self, run, who=None):
        """Link an exam run to the finished model (one side)."""
        return self.ok(self.post(f"/engagements/{self.eid}/evals", {"run_id": run["id"]}, who))

    def result(self, answer="4", tag=None):
        """Run the exam on the model; the group links it and the lab confirms."""
        v = self.link(self.run_exam(answer, tag or self.job["model_tag"]))
        return self.ok(self.post(f"/engagements/{self.eid}/evals/{v['id']}/confirm", {}, self.staff))

    def accept(self, **kw):
        body = {"job_id": self.job["id"], "weights_sha256": self.job["result"]["weights_sha256"],
                "note": "We compared 20 answers by hand.", **kw}
        return self.post(f"/engagements/{self.eid}/accept", body)


def make_world(db, make_user, client) -> World:
    admin, expert, member, out = make_user("Ada Admin"), make_user("Eli Expert"), make_user("Mia Member"), make_user("Out")
    g = create_group(db, "BioLab", member.id)
    db.commit()
    w = World(db=db, client=client, make_user=make_user, admin=admin, expert=expert, member=member, out=out, group=g,
              admin_h=auth(admin, "admin"), staff=auth(expert, "ftlab_staff"), member_h=auth(member), out_h=auth(out))
    w.lab = w.ok(w.post("/labs", {"name": "Structural biology lab", "field": "Structural Biology", "capacity": 1}, w.admin_h))
    w.ok(w.post(f"/labs/{w.lab['id']}/staff", {"user_id": expert.id, "title": "Lead"}, w.admin_h))
    return w
