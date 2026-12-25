import json

from sqlalchemy import select

from agora.modules.houseexam.models import ExamBlob, ExamItem, ExamRun
from agora.modules.houseexam.runners import FakeRunner
from tests.conftest import auth

from .helpers import E, add_items, judge, opt_in, override, setup, start


def test_items_encrypted_and_membership(db, make_user, client):
    _a, b, out, _g, exam = setup(db, make_user, client)
    r = client.post(f"{E}/{exam['id']}/items", json={"question": "Capital of France?", "reference": "Paris", "kind": "exact"},
                    headers=auth(b))
    assert r.status_code == 200 and r.json()["status"] == "draft"
    blob = db.execute(select(ExamBlob)).scalars().first()
    assert b"Paris" not in blob.ciphertext
    eid = exam["id"]
    run = "r" * 32
    for method, path in (("get", ""), ("get", "/items"), ("get", "/runs"), ("get", "/endpoints"), ("delete", ""),
                         ("post", "/runner-bundle"), ("get", f"/runs/{run}"), ("get", f"/runs/{run}/answers"),
                         ("post", f"/runs/{run}/cancel"), ("get", "/compare?current=a&candidate=b")):
        assert getattr(client, method)(f"{E}/{eid}{path}", headers=auth(out)).status_code == 403, path
    assert client.get(E, headers=auth(out)).json() == []


def test_list_shows_every_exam_of_my_groups_with_counts(db, make_user, client):
    from agora.core.groups import create_group, remove_member

    a, b, out, g, exam = setup(db, make_user, client)
    other = create_group(db, "Other", out.id, [])
    db.commit()
    client.post(E, json={"group_id": other.id, "title": "Theirs"}, headers=auth(out))
    add_items(client, exam["id"], a, 2)
    client.post(f"{E}/{exam['id']}/items", json={"question": "q", "reference": "r"}, headers=auth(b))
    start(client, exam["id"], b)
    [row] = client.get(E, headers=auth(b)).json()
    assert row["title"] == "Our exam" and row["group_name"] == "Lab"
    assert row["questions"] == {"approved": 2, "draft": 1} and row["runs"]["done"] == 1
    assert client.get(E, params={"group_id": other.id}, headers=auth(b)).status_code == 403
    remove_member(db, g.id, b.id)
    db.commit()
    assert client.get(E, headers=auth(b)).json() == []
    assert client.get(f"{E}/{exam['id']}/items", headers=auth(b)).status_code == 403


def test_draft_review_run_compare(db, make_user, client, fake_llm):
    a, b, _out, _g, exam = setup(db, make_user, client)
    eid = exam["id"]
    drafts = [{"question": f"What is {i}+{i}?", "reference": str(2 * i), "kind": "numeric", "tolerance": 0} for i in range(1, 7)]
    material = {"material": [{"kind": "qa", "text": "sums"}]}
    assert client.post(f"{E}/{eid}/draft", json=material, headers=auth(a)).status_code == 403  # AI not turned on
    assert client.get(f"{E}/{eid}", headers=auth(a)).json()["ai_drafting"] == {"available": False, "why_not": "opt_in"}
    opt_in(db, a)
    fake_llm.responses.append(json.dumps(drafts))
    r = client.post(f"{E}/{eid}/draft", json=material, headers=auth(a))
    assert r.status_code == 200 and len(r.json()) == 5
    assert all(i["drafted_by_ai"] and i["status"] == "draft" for i in r.json())
    assert "sums" not in fake_llm.calls[-1]["system"]  # untrusted material stays out of the system prompt
    agent = make_user("Bot", is_agent=True)
    for it in r.json():
        url = f"{E}/{eid}/items/{it['id']}/review"
        assert client.post(url, json={"approve": True}, headers=auth(agent)).status_code == 403
        assert client.post(url, json={"approve": True}, headers=auth(b)).status_code == 200
        assert client.post(url, json={"approve": True}, headers=auth(b)).status_code == 409
    k = client.post(f"{E}/{eid}/keep", json={"question": "Q?", "answer": "wrong", "correct": False, "correction": "right"},
                    headers=auth(a))
    assert k.json()["status"] == "approved"

    def smart(q):
        return "right" if "Q?" in q else str(2 * int(q.split("What is ")[1].split("+")[0]))

    with judge(lambda item, out: 1.0 if "right" in out else 0.0):
        with override("fake", FakeRunner(default="0", label="old")):
            bad = start(client, eid, a).json()
        with override("fake", FakeRunner(responder=smart, label="new")):
            good = start(client, eid, a).json()
    assert good["status"] == bad["status"] == "done" and good["score"] == 1.0 and bad["score"] == 0.0
    cmp = client.get(f"{E}/{eid}/compare", params={"current": bad["id"], "candidate": good["id"]}, headers=auth(b)).json()
    assert cmp["verdict"] == "switch" and len(cmp["changed"]) == 6 and cmp["better"] == 6
    same = client.get(f"{E}/{eid}/compare", params={"current": bad["id"], "candidate": bad["id"]}, headers=auth(b))
    assert same.status_code == 400
    r = client.patch(f"{E}/{eid}", json={"current_run_id": good["id"], "title": " Renamed "}, headers=auth(b)).json()
    assert r["current_model"] == "new" and r["title"] == "Renamed"


def test_contamination_guard_and_canary(db, make_user, client):
    a, _b, _out, _g, exam = setup(db, make_user, client)
    eid = exam["id"]
    client.post(f"{E}/{eid}/keep", json={"question": "Q", "answer": "A", "correct": True}, headers=auth(a))
    assert start(client, eid, a, "builtin:deep").status_code == 403
    r = client.post(f"{E}/{eid}/runs", json={"provider": "fake", "consent_providers": []}, headers=auth(a))
    assert r.status_code == 403
    with override("fake", FakeRunner(responder=lambda q: q)) as leaky:  # echoes, including the canary
        r = start(client, eid, a)
    assert r.json()["canary_leak"] is True and exam["canary"] in leaky.seen[0]
    assert r.json()["status"] == "needs_grading"


def test_agents_can_add_questions_but_never_read_them(db, make_user, client):
    from agora.core.groups import add_member

    a, _b, _out, g, exam = setup(db, make_user, client, ai_policy="post")
    bot = make_user("Bot", is_agent=True)
    add_member(db, g.id, bot.id)
    db.commit()
    eid = exam["id"]
    add_items(client, eid, a)
    run = start(client, eid, a).json()
    r = client.post(f"{E}/{eid}/items", json={"question": "Q", "reference": "secret ref"}, headers=auth(bot))
    assert r.status_code == 200 and "secret ref" not in r.text and r.json()["drafted_by_ai"] is True
    for path in ("/items", f"/runs/{run['id']}/answers"):
        assert client.get(f"{E}/{eid}{path}", headers=auth(bot)).status_code == 403
    assert client.get(f"{E}/{eid}", headers=auth(bot)).status_code == 200
    for path in ("/runner-bundle", f"/runs/{run['id']}/cancel"):
        assert client.post(f"{E}/{eid}{path}", headers=auth(bot)).status_code == 403


def test_bad_questions_are_refused(db, make_user, client):
    a, _b, _out, _g, exam = setup(db, make_user, client)
    url = f"{E}/{exam['id']}/items"
    for body in ({"question": "  ", "reference": "x"}, {"question": "q", "reference": "\n"},
                 {"question": "q", "reference": "nan", "kind": "numeric"}, {"question": "q", "reference": "1e999", "kind": "numeric"},
                 {"question": "q", "reference": "four", "kind": "numeric"}):
        assert client.post(url, json=body, headers=auth(a)).status_code == 400, body
    for body in ({"question": "q", "reference": "1", "kind": "numeric", "tolerance": -1}, {"question": "q" * 8001, "reference": "1"},
                 {"question": "q", "reference": "1", "kind": "essay"}):
        assert client.post(url, json=body, headers=auth(a)).status_code == 422, body
    r = client.post(f"{E}/{exam['id']}/keep", json={"question": "q", "answer": " ", "correct": True}, headers=auth(a))
    assert r.status_code == 400 and "right answer" in r.json()["detail"]


def test_edit_reject_retire(db, make_user, client):
    a, b, _out, _g, exam = setup(db, make_user, client)
    eid = exam["id"]
    ids = [client.post(f"{E}/{eid}/items", json={"question": f"q{i}", "reference": "1", "kind": "numeric"},
                       headers=auth(b)).json()["id"] for i in range(2)]
    new = client.post(f"{E}/{eid}/items/{ids[0]}/review", json={"approve": True, "edits": {"reference": "2"}}, headers=auth(a)).json()
    assert new["id"] != ids[0] and new["supersedes"] == ids[0] and new["version"] == 2 and new["content"]["reference"] == "2"
    bad = client.post(f"{E}/{eid}/items/{ids[1]}/review", json={"approve": True, "edits": {"reference": "two"}}, headers=auth(a))
    assert bad.status_code == 400 and db.get(ExamItem, ids[1]).status == "draft"  # nothing half done
    ref = db.get(ExamItem, ids[1]).store_ref
    gone = client.post(f"{E}/{eid}/items/{ids[1]}/review", json={"approve": False}, headers=auth(a)).json()
    assert gone["status"] == "rejected" and gone["content"] is None
    db.expire_all()
    assert db.get(ExamBlob, ref) is None  # a rejected draft's text is erased
    assert [i["status"] for i in client.get(f"{E}/{eid}/items", headers=auth(a)).json()] == ["retired", "approved"]
    assert client.post(f"{E}/{eid}/items/{new['id']}/retire", headers=auth(b)).json()["status"] == "retired"
    assert client.post(f"{E}/{eid}/items/{new['id']}/retire", headers=auth(b)).status_code == 409
    assert start(client, eid, a).status_code == 400  # no approved questions left


def test_unusable_ai_drafts_do_not_break_the_screen(db, make_user, client, fake_llm):
    a, _b, _out, _g, exam = setup(db, make_user, client)
    opt_in(db, a)
    url = f"{E}/{exam['id']}/draft"
    ask = {"material": [{"text": "notes"}]}
    for raw in ("no json here", "]oops[", '["just text", 4, null, {"kind": "numeric", "question": "q", "reference": "x"}]', "{}"):
        fake_llm.responses.append(raw)
        r = client.post(url, json=ask, headers=auth(a))
        assert r.status_code == 200 and r.json() == [], raw
    assert client.post(url, json={"material": [{"text": "   "}]}, headers=auth(a)).status_code == 400


def test_people_only_groups_keep_ai_out(db, make_user, client, fake_llm):
    a, _b, _out, _g, exam = setup(db, make_user, client, ai_policy="humans_only")
    opt_in(db, a)
    eid = exam["id"]
    add_items(client, eid, a)
    assert client.post(f"{E}/{eid}/draft", json={"material": [{"text": "x"}]}, headers=auth(a)).status_code == 403
    r = start(client, eid, a, "builtin:standard")
    assert r.status_code == 403 and "people only" in r.json()["detail"]
    models = {m["id"]: m for m in client.get(f"{E}/{eid}", headers=auth(a)).json()["models"]}
    assert not models["builtin:standard"]["available"] and models["group_server"]["available"]
    assert fake_llm.calls == []


def test_archived_group_is_read_only(db, make_user, client):
    a, _b, _out, g, exam = setup(db, make_user, client)
    add_items(client, exam["id"], a)
    db.refresh(g)
    g.status = "archived"
    db.commit()
    assert client.get(f"{E}/{exam['id']}/items", headers=auth(a)).status_code == 200
    assert start(client, exam["id"], a).status_code == 409
    assert client.post(E, json={"group_id": g.id, "title": "New"}, headers=auth(a)).status_code == 409


def test_admin_deletes_an_exam_with_everything_in_it(db, make_user, client):
    a, b, _out, _g, exam = setup(db, make_user, client, providers=("fake", "group_server"))
    eid = exam["id"]
    add_items(client, eid, a, 2)
    start(client, eid, a)
    client.post(f"{E}/{eid}/runner-bundle", headers=auth(a))
    assert client.delete(f"{E}/{eid}", headers=auth(b)).status_code == 403
    assert client.delete(f"{E}/{eid}", headers=auth(a)).json() == {"deleted": True}
    assert client.get(f"{E}/{eid}", headers=auth(a)).status_code == 404
    db.expire_all()
    assert not db.scalars(select(ExamBlob)).all() and not db.scalars(select(ExamItem)).all() and not db.scalars(select(ExamRun)).all()


def test_export_and_delete(db, make_user, client):
    from agora.core import events
    from agora.modules.houseexam import api

    a, _b, _out, _g, exam = setup(db, make_user, client, providers=("fake", "group_server"))
    eid = exam["id"]
    add_items(client, eid, a)
    client.post(f"{E}/{eid}/endpoints", json={"label": "Ours", "base_url": "https://models.example.org", "model": "m",
                                              "api_key": "sk-hidden"}, headers=auth(a))
    client.post(f"{E}/{eid}/runner-bundle", headers=auth(a))
    start(client, eid, a)
    data = api.export_user_data(db, a.id)
    assert all(data[k] for k in ("exams_created", "items", "runs_consented", "endpoints_added", "downloads"))
    assert "sk-hidden" not in str(data)
    events.publish(db, "user.deleted", {"user_id": a.id})
    db.flush()
    assert not any(api.export_user_data(db, a.id).values())
    from agora.core.db import Base

    for t in Base.metadata.sorted_tables:
        if t.name.startswith("houseexam_"):
            assert a.id not in str(db.execute(select(t)).all()), t.name
