"""An exam result is tied to a model by two people, one from each side, and never moves money."""
from agora.core.groups import add_member
from agora.modules.escrow import api as escrow_api
from tests.conftest import auth


def _answer(w, v, answer="confirm", who=None, note=""):
    return w.post(f"/engagements/{w.eid}/evals/{v['id']}/{answer}", {"note": note}, who)


def test_both_sides_must_stand_behind_a_result(w, db):
    w.trained(exam=True)
    v = w.link(w.run_exam("4", w.job["model_tag"]))
    assert v["status"] == "waiting" and w.detail()["ready_to_accept"] == [] and w.accept().status_code == 409
    second = w.make_user("Second member")
    add_member(db, w.group.id, second.id)
    db.commit()
    assert _answer(w, v).status_code == 403 and _answer(w, v, who=auth(second)).status_code == 403  # same side
    assert _answer(w, v, who=w.out_h).status_code == 404
    assert w.detail()["evals"][0]["can_answer"] is False and w.detail(w.staff)["evals"][0]["can_answer"] is True
    w.ok(_answer(w, v, who=w.staff))
    e = w.detail()["evals"][0]
    assert (e["by"], e["answered_by"], e["status"]) == ("Mia Member", "Eli Expert", "confirmed")
    assert _answer(w, v, who=w.staff).status_code == 409
    w.ok(w.accept())


def test_lab_staff_in_the_group_cannot_answer_themselves(w, db):
    w.trained(exam=True)
    add_member(db, w.group.id, w.expert.id)
    db.commit()
    v = w.link(w.run_exam("4", w.job["model_tag"]), w.staff)
    assert _answer(w, v, who=w.staff).status_code == 403
    w.ok(_answer(w, v))


def test_a_refused_result_needs_a_reason_and_does_not_count(w):
    w.trained(exam=True)
    run = w.run_exam("4", w.job["model_tag"])
    v = w.link(run)
    assert _answer(w, v, "refuse", w.staff).status_code == 400
    w.ok(_answer(w, v, "refuse", w.staff, "That was the starting model"))
    d = w.detail()
    assert d["ready_to_accept"] == [] and d["evals"][0]["answer_note"] == "That was the starting model"
    again = w.link(run)  # the mix-up is cleared: it can be linked again, and needs a new answer
    assert again["id"] != v["id"] and again["status"] == "waiting"


def test_the_best_of_many_tries_cannot_be_picked(w):
    w.trained(exam=True)
    good = w.run_exam("4", w.job["model_tag"])
    w.run_exam("5", w.job["model_tag"])
    r = w.post(f"/engagements/{w.eid}/evals", {"run_id": good["id"]})
    assert r.status_code == 409 and "latest" in r.json()["detail"]
    w.result("4")
    w.run_exam("5", w.job["model_tag"])  # run again, not added
    assert w.accept().status_code == 409


def test_a_result_of_an_earlier_plan_can_no_longer_be_confirmed(w):
    w.trained(exam=True)
    v = w.link(w.run_exam("4", w.job["model_tag"]))
    w.exam_plan()
    assert _answer(w, v, who=w.staff).status_code == 409
    w.ok(w.agree())
    assert _answer(w, v, who=w.staff).status_code == 409 and w.accept().status_code == 409


def test_a_paid_exam_plan_waits_for_both_signatures_on_the_deal(w, db):
    w.trained(exam=True, price_minor=5000)
    deal = w.detail()["deal_id"]
    before = escrow_api.deal_status(db, deal)
    assert [m["condition"] for m in before["milestones"]] == ["both_sign_off"]
    w.result("4")
    w.ok(w.accept())
    after = escrow_api.deal_status(db, deal)
    assert [m["state"] for m in after["milestones"]] == [m["state"] for m in before["milestones"]]
    assert after["state"] == before["state"]
