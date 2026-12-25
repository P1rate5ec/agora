"""The plan: versions, fingerprints, price, exam choice, ending."""
import pytest

from agora.core.groups import add_member
from agora.modules.ftlabs import common


@pytest.fixture
def off(monkeypatch):
    """Switch neighbours off for the labs."""
    def _off(*names):
        real = common.release.is_running
        monkeypatch.setattr(common.release, "is_running", lambda m: m not in names and real(m))
    return _off


def test_agree_names_the_exact_plan(w):
    w.request()
    old = w.plan()["terms"]["sha256"]
    assert w.post(f"/engagements/{w.eid}/agree").status_code == 422
    new = w.plan(plan_note="We changed the timing")["terms"]
    assert new["version"] == 2 and new["sha256"] != old
    assert w.post(f"/engagements/{w.eid}/agree", {"terms_sha256": old}).status_code == 409
    assert w.ok(w.post(f"/engagements/{w.eid}/agree", {"terms_sha256": new["sha256"]}))["status"] == "agreed"
    assert w.plan()["status"] == "scoped"  # a new version needs a new yes
    assert w.post(f"/engagements/{w.eid}/jobs", {}, w.staff).status_code == 409


def test_only_a_group_admin_agrees(w, db):
    w.request()
    w.plan()
    other = w.make_user("Plain")
    add_member(db, w.group.id, other.id)
    db.commit()
    from tests.conftest import auth

    assert w.agree(auth(other)).status_code == 403
    assert w.agree(w.staff).status_code in (403, 404)


def test_exam_must_exist_and_have_questions(w):
    w.request()
    body = {"acceptance_mode": "exam", "acceptance_threshold": 0.9}
    w.plan(expect=400, **body)
    w.plan(expect=400, acceptance_exam_id="nope", **body)
    w.make_exam()
    w.plan(expect=400, acceptance_exam_id=w.exam["id"], **body)  # never run: nobody knows it works
    assert w.ok(w.get(f"/engagements/{w.eid}/exams", w.staff)) == []
    w.run_exam("5")
    [x] = w.ok(w.get(f"/engagements/{w.eid}/exams", w.staff))
    assert x["questions"] == 1 and "items" not in x
    w.plan(acceptance_exam_id=w.exam["id"], **body)
    for bad in (0, 1.5, -1):
        w.plan(expect=400, acceptance_exam_id=w.exam["id"], acceptance_mode="exam", acceptance_threshold=bad)


def test_without_payments_a_price_is_refused(w, off):
    off("escrow")
    w.request()
    assert "Payments" in w.plan(expect=400, price_minor=500)["detail"]
    w.plan()
    assert w.ok(w.agree())["deal_id"] is None
    assert w.ok(w.get("/options"))["payments_available"] is False


def test_a_deal_that_cannot_be_made_stops_the_agreement(w, monkeypatch):
    from agora.modules.escrow import api as escrow_api

    w.request()
    w.plan(price_minor=500)

    def boom(*a, **k):
        raise RuntimeError("no")
    monkeypatch.setattr(escrow_api, "create_deal", boom)
    r = w.agree()
    assert r.status_code == 409 and "nothing was agreed" in r.json()["detail"]
    assert w.detail()["status"] == "scoped"


def test_without_house_exam_the_group_checks_itself(w, off):
    off("houseexam", "ipregistry")
    o = w.ok(w.get("/options"))
    assert not o["exam_available"] and not o["ownership_available"]
    w.request()
    assert "House Exam" in w.plan(expect=400, acceptance_mode="exam", acceptance_exam_id="x", acceptance_threshold=0.5)["detail"]
    w.plan()
    w.ok(w.agree())
    w.source()
    job = w.train()
    w.work()
    w.finish()
    w.job = next(j for j in w.detail()["jobs"] if j["id"] == job["id"])
    assert w.post(f"/engagements/{w.eid}/evals", {"run_id": "x"}).status_code == 409
    assert w.accept(note="ok").status_code == 400  # say how it was checked
    d = w.ok(w.accept())
    assert d["accepted"]["mode"] == "manual" and d["accepted"]["by"] == "Mia Member"
    assert "accepted_manually" in [h["kind"] for h in d["history"]]
    h = w.ok(w.post(f"/engagements/{w.eid}/handover"))
    assert h["registration"] == "unavailable" and h["ip_title_id"] is None
    assert w.post(f"/engagements/{w.eid}/handover/register").status_code == 409


def test_ownership_can_be_registered_later(w, monkeypatch):
    real = common.release.is_running
    monkeypatch.setattr(common.release, "is_running", lambda m: m != "ipregistry" and real(m))
    w.trained()
    w.ok(w.accept())
    assert w.ok(w.post(f"/engagements/{w.eid}/handover"))["registration"] == "unavailable"
    monkeypatch.setattr(common.release, "is_running", real)
    h = w.ok(w.post(f"/engagements/{w.eid}/handover/register"))
    assert h["registration"] == "registered" and h["ip_title_id"]
    # without a rulebook the model belongs to the group, not to the admin who clicked
    assert [(o["name"], o["share_bps"]) for o in h["owners"]] == [(w.group.name, 10000)]


def test_lab_declines_and_group_cancels(w):
    w.request()
    assert w.post(f"/engagements/{w.eid}/end", {}, w.staff).status_code == 400  # a reason is needed
    d = w.ok(w.post(f"/engagements/{w.eid}/end", {"note": "Not our field"}, w.staff))
    assert d["status"] == "declined" and d["end_reason"] == "Not our field"
    w.request()
    w.plan()
    w.ok(w.agree())
    w.source()
    job = w.train()
    d = w.ok(w.post(f"/engagements/{w.eid}/end", {"note": "Changed our mind"}))
    assert d["status"] == "cancelled" and [j["status"] for j in d["jobs"] if j["id"] == job["id"]] == ["cancelled"]
    assert w.post(f"/engagements/{w.eid}/sources", {}).status_code == 422
    assert w.plan(expect=409)
    assert w.ok(w.get("/labs"))[0]["free_places"] == 1  # the place is free again


def test_open_requests_per_group_are_limited(w):
    for _ in range(5):
        w.request()
    assert w.post(f"/labs/{w.lab['id']}/engagements", {"group_id": w.group.id, "goal": "one more"}).status_code == 409
