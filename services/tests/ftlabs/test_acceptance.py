"""Which exam runs count, and that acceptance and hand-over are about one exact model."""
import pytest

from agora.modules.ftlabs import training
from agora.modules.ftlabs.storage import PracticeStore
from tests.conftest import auth


def _eval(w, run, **kw):
    return w.post(f"/engagements/{w.eid}/evals", {"run_id": run["id"], **kw})


def test_only_a_full_run_of_the_agreed_exam_on_this_model_counts(w):
    w.make_exam()
    w.add_question("3+3", "6")
    tag = w.trained(exam=True)["model_tag"]
    assert tag.endswith(w.job["result"]["weights_sha256"][:12])
    assert "tag" in _eval(w, w.run_exam("4", "another model")).json()["detail"]
    # results sent for one easy question only
    item = w.client.get(f"/v1/houseexam/exams/{w.exam['id']}/items", headers=w.member_h).json()[0]
    part = w.client.post(f"/v1/houseexam/exams/{w.exam['id']}/runner-results", headers=w.member_h, json={
        "model_label": tag, "results": [{"item_id": item["id"], "score": 1}]}).json()
    assert "every question" in _eval(w, part).json()["detail"]
    # an easy exam made afterwards
    other = w.client.post("/v1/houseexam/exams", json={"group_id": w.group.id, "title": "Easy"}, headers=w.member_h).json()
    main, w.exam = w.exam, other
    w.add_question("1+1", "2")
    assert "another exam" in _eval(w, w.run_exam("2", tag)).json()["detail"]
    w.exam = main
    w.add_question("5+5", "10")  # the agreed exam is changed: a new version
    r = w.run_exam("4", tag)
    assert "changed" in _eval(w, r).json()["detail"]
    rows = w.ok(w.get(f"/engagements/{w.eid}/jobs/{w.job['id']}/exam-runs"))
    assert rows and all(x["why_not"] for x in rows)
    assert w.accept().status_code == 409


def test_an_ai_agent_cannot_record_or_accept(w, db):
    w.trained()
    bot = w.make_user("Bot", is_agent=True, owner_user_id=w.member.id)
    from agora.core.groups import add_member

    w.group.ai_policy = "open"
    db.commit()
    add_member(db, w.group.id, bot.id)
    db.commit()
    h = auth(bot, "agent")
    for path in ("evals", "accept", "agree", "handover", "end"):
        assert w.post(f"/engagements/{w.eid}/{path}", {}, h).status_code == 403, path


def test_a_later_failed_exam_blocks_acceptance(w):
    tag = w.trained(exam=True)["model_tag"]
    w.ok(_eval(w, w.run_exam("4", tag)))
    assert w.detail()["ready_to_accept"] == [w.job["id"]]
    w.ok(_eval(w, w.run_exam("5", tag)))
    assert w.detail()["ready_to_accept"] == [] and w.accept().status_code == 409


def test_a_result_belongs_to_one_model(w):
    first = w.trained(exam=True)
    w.ok(_eval(w, w.run_exam("4", first["model_tag"])))
    w.train()
    w.work()
    w.finish()
    second = w.detail()["jobs"][-1]
    assert second["result"]["weights_sha256"] != first["result"]["weights_sha256"]
    w.job = second
    assert w.accept().status_code == 409
    w.job = first
    assert w.ok(w.accept())["accepted"]["weights_sha256"] == first["result"]["weights_sha256"]


def test_changed_file_is_never_accepted_or_handed_over(w):
    w.trained()

    class Changed(PracticeStore):
        def get(self, key):
            return super().get(key) + b"x"

    good = training.get_backend().store
    training.get_backend().store = Changed()
    assert "fingerprint" in w.accept().json()["detail"]
    training.get_backend().store = good
    w.ok(w.accept())
    training.get_backend().store = Changed()
    assert w.post(f"/engagements/{w.eid}/handover").status_code == 409
    training.get_backend().store = good
    assert w.post(f"/engagements/{w.eid}/handover", {"weights_sha256": "z" * 64}).status_code == 422
    assert w.post(f"/engagements/{w.eid}/handover", {"weights_sha256": "a" * 64}).status_code == 409
    w.ok(w.post(f"/engagements/{w.eid}/handover", {"weights_sha256": w.job["result"]["weights_sha256"].upper()}))
    assert w.post(f"/engagements/{w.eid}/handover").status_code == 409  # once


def test_download_is_for_the_group_only(w):
    import hashlib

    w.trained()
    name = w.job["result"]["weights_file"]
    path = f"/engagements/{w.eid}/jobs/{w.job['id']}/files/"
    r = w.get(path + name)
    assert r.status_code == 200 and hashlib.sha256(r.content).hexdigest() == w.job["result"]["weights_sha256"]
    assert w.get(path + name, w.staff).status_code == 403 and w.get(path + name, w.out_h).status_code == 404
    for bad in ("other.bin", "..%2F..%2Fjob.json", "%2Fetc%2Fpasswd"):
        assert w.get(path + bad).status_code == 404
    w.ok(w.accept())
    w.ok(w.post(f"/engagements/{w.eid}/handover"))
    w.ok(w.post(f"/engagements/{w.eid}/remove-files"))
    assert w.get(path + name).status_code == 404


def test_practice_scores_never_reach_a_payment(w, monkeypatch):
    from agora.modules.escrow import api as escrow_api

    calls = []
    monkeypatch.setattr(escrow_api, "record_score", lambda *a, **k: calls.append(a))
    tag = w.trained(exam=True, price_minor=100000)["model_tag"]
    w.ok(_eval(w, w.run_exam("4", tag)))
    w.ok(w.accept())
    assert calls == [] and "payment_not_told" in [h["kind"] for h in w.detail()["history"]]


def test_group_can_ask_for_changes(w):
    w.trained()
    assert w.post(f"/engagements/{w.eid}/request-changes", {}).status_code == 400
    d = w.ok(w.post(f"/engagements/{w.eid}/request-changes", {"note": "Units are wrong"}))
    assert d["status"] == "trained" and d["history"][-1]["note"] == "Units are wrong"


@pytest.mark.parametrize("content", [{}, {"a": " "}])
def test_empty_cards_are_refused(w, content):
    w.request()
    assert w.post(f"/engagements/{w.eid}/cards", {"kind": "model", "content": content}).status_code == 400
