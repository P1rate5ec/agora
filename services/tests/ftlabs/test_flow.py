"""The whole journey over HTTP, with the practice backend and with House Exam as the acceptance test."""
from agora.core import events
from agora.modules.ftlabs import api, common
from tests.conftest import auth


def test_engagement_lifecycle(w):
    e = w.request()
    assert e["training_location"] == "group_workspace" and e["requested_by"] == "Mia Member"
    assert w.get(f"/engagements/{w.eid}", w.out_h).status_code == 404
    assert w.post(f"/engagements/{w.eid}/scope", {"acceptance_mode": "manual"}, auth(w.expert)).status_code == 404  # no staff role
    r = w.exam_plan(milestones=[{"title": "data audit"}], price_minor=100000)
    assert r["status"] == "scoped" and r["plan_estimate"]["gpu_hours"] > 0
    assert w.post(f"/engagements/{w.eid}/jobs", {}, w.staff).status_code == 409
    r = w.ok(w.agree())
    assert r["status"] == "agreed" and r["deal_id"] and r["terms"]["agreed"]
    bad = {"descriptor": {"name": "maps", "rows": "x"}, "licence": "own-work", "consent_basis": "ours"}
    assert w.post(f"/engagements/{w.eid}/sources", bad).status_code == 400
    assert w.post(f"/engagements/{w.eid}/jobs", {}, w.staff).status_code == 409  # no data yet
    w.source()
    j = w.train()
    assert j["estimate"]["gpu_hours"] > 0 and j["status"] == "queued" and j["queue_position"] == 1 and j["practice"]
    assert w.detail()["status"] == "training"
    assert w.work()["started"] == 1
    assert w.work(45)["running"] == 1 and 0 < w.detail()["jobs"][0]["progress"] < 100
    assert w.finish()["succeeded"] == 1
    d = w.detail()
    assert d["status"] == "trained" and d["ready_to_accept"] == []
    w.job = d["jobs"][0]
    assert w.ok(w.post(f"/engagements/{w.eid}/cards", {"kind": "model", "content": {"intended_use": "QA"}}, w.staff))["version"] == 1
    assert w.post(f"/engagements/{w.eid}/handover").status_code == 409
    failing = w.run_exam("5", w.job["model_tag"])
    v = w.link(failing, w.staff)
    assert v["passed"] is False and w.ok(w.post(f"/engagements/{w.eid}/evals/{v['id']}/confirm"))["status"] == "confirmed"
    assert w.accept().status_code == 409
    good = w.run_exam("4", w.job["model_tag"])
    v = w.link(good, w.staff)
    assert v["passed"] and w.accept().status_code == 409  # one side alone is not enough
    w.ok(w.post(f"/engagements/{w.eid}/evals/{v['id']}/confirm"))
    assert w.accept(weights_sha256="0" * 64).status_code == 409  # not the model they looked at
    assert w.post(f"/engagements/{w.eid}/accept", {"job_id": w.job["id"], "weights_sha256": "0" * 64}, w.staff).status_code == 403
    assert w.ok(w.accept())["accepted"]["mode"] == "exam"
    h = w.ok(w.post(f"/engagements/{w.eid}/handover"))
    assert h["ip_title_id"] and h["registration"] == "registered" and h["unlinked_sources"] == 0
    assert h["weights_sha256"] == w.job["result"]["weights_sha256"]
    d = w.detail()
    assert d["status"] == "handed_over"
    kinds = [x["kind"] for x in d["history"]]
    for k in ("requested", "plan_proposed", "agreed", "source_added", "training_started", "training_done", "exam_failed",
              "exam_passed", "accepted", "handed_over"):
        assert k in kinds, kinds


def test_every_step_tells_the_other_side(w, monkeypatch):
    told = []
    monkeypatch.setattr(common, "notify", lambda db, uid, kind, title, body="", data=None: told.append((uid, kind, title, data)))
    w.trained()
    w.ok(w.accept())
    w.ok(w.post(f"/engagements/{w.eid}/handover"))
    staff = {k for u, k, _, _ in told if u == w.expert.id}
    group = {k for u, k, _, _ in told if u == w.member.id}
    assert {"ftlabs.requested", "ftlabs.agreed", "ftlabs.data", "ftlabs.training", "ftlabs.accepted", "ftlabs.handover"} <= staff
    assert {"ftlabs.plan", "ftlabs.training"} <= group
    assert w.admin.id not in {u for u, *_ in told}  # only the people concerned
    assert not any("ftlabs" in t or "_" in t for _, _, t, _ in told)  # plain titles
    assert all(d["link"] == f"/fine-tuning-labs/{w.eid}" for *_, d in told)


def test_members_never_see_paths_or_raw_errors(w):
    w.trained()
    text = w.client.get(f"/v1/ftlabs/engagements/{w.eid}", headers=w.member_h).text
    for word in ("file://", "/tmp", "backend_ref", "lease", "practice:", w.expert.id, w.member.id):
        assert word not in text, word


def test_capacity_and_export(w, db):
    w.make_exam()
    first = w.request()["id"]
    second = w.request()["id"]
    w.eid = first
    w.exam_plan()
    w.eid = second
    w.plan(expect=409)  # the lab has one place
    assert w.ok(w.get("/labs"))[0]["free_places"] == 0
    assert api.export_user_data(db, w.member.id)["engagements"]
    events.publish(db, "user.deleted", {"user_id": w.member.id})
    db.flush()
    out = api.export_user_data(db, w.member.id)
    assert out["engagements"] == [] and out["actions"] == []


def test_labs_name_their_team_without_ids(w):
    lab = w.ok(w.get("/labs"))[0]
    assert lab["staff"] == [{"name": "Eli Expert", "title": "Lead"}] and not lab["is_team"]
    assert w.ok(w.get("/labs", w.admin_h))[0]["staff"][0]["user_id"] == w.expert.id
    assert w.post("/labs", {"name": "x", "field": "y"}).status_code == 403
    path = f"/labs/{w.lab['id']}/staff"
    assert w.post(path, {"user_id": "nobody"}, w.admin_h).status_code == 404
    w.ok(w.post(path, {"user_id": w.expert.id, "title": "Head"}, w.admin_h))  # again: the title changes, no second row
    assert [s["title"] for s in w.ok(w.get("/labs"))[0]["staff"]] == ["Head"]
    assert w.client.delete(f"/v1/ftlabs{path}/{w.expert.id}", headers=w.admin_h).status_code == 200
    assert w.ok(w.get("/labs"))[0]["staff"] == []


def test_lists_show_which_side_i_am_on(w):
    w.request()
    assert [(r["as_group"], r["as_staff"], r["lab_name"], r["group_name"]) for r in w.ok(w.get("/engagements"))] == [
        (True, False, "Structural biology lab", "BioLab")]
    assert w.ok(w.get("/engagements", w.staff))[0]["as_staff"]
    assert w.ok(w.get("/engagements", w.out_h)) == [] and w.ok(w.get("/engagements", auth(w.expert))) == []
