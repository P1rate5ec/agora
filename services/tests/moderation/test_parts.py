"""A report about a whole several people wrote in: staff see the parts and act on the person who wrote the bad one."""
from __future__ import annotations

from agora.modules.moderation import content
from agora.modules.moderation.models import AuditLog, Report
from agora.modules.secondopinion.models import Answer, Escalation
from agora.modules.settleit.models import SIDispute, SIResponse
from tests.conftest import auth
from tests.moderation.test_content_reports import STAFF, _notices, _report, _resolve
from tests.moderation.test_content_roundtrip import _fill


def _record(db, ada, bo, words="You are a fraud"):
    d = _fill(SIDispute, ("topic",), ada.id)
    d.party_a_id, d.party_b_id, d.escrow_note = ada.id, bo.id, ""
    db.add(d)
    db.flush()
    r = _fill(SIResponse, ("text",), bo.id)
    r.dispute_id, r.user_id, r.text = d.id, bo.id, words
    db.add(r)
    db.commit()
    return d, r


def _content(client, staff, rid):
    return client.get(f"/v1/moderation/queue/{rid}/content", headers=auth(staff, STAFF)).json()


def test_staff_point_the_report_at_the_part_and_its_author_is_told(client, db, make_user):
    ada, bo, member, staff, other = (make_user() for _ in range(5))
    d, r = _record(db, ada, bo)
    rid = _report(client, member, f"settleit:record:{d.id}").json()["id"]
    part = next(p for p in _content(client, staff, rid)["parts"] if p["label"] == "Response in Settle It")
    assert part["author_id"] == bo.id and part["text"] == [{"name": "text", "text": "You are a fraud"}] and not part["removed"]
    row = client.post(f"/v1/moderation/queue/{rid}/part", json={"target_id": part["target_id"]}, headers=auth(staff, STAFF)).json()
    assert row["label"] == "Response in Settle It" and row["target_user_id"] == bo.id and row["status"] == "open"
    assert _resolve(client, staff, rid, "remove_content").status_code == 200
    db.expire_all()
    assert db.get(SIResponse, r.id).text == content.MARK
    assert [k for k, *_ in _notices(db, bo.id)] == ["moderation.removed"] and not _notices(db, ada.id)
    act = client.get("/v1/moderation/me/actions", headers=auth(bo)).json()[0]
    ap = client.post(f"/v1/moderation/actions/{act['id']}/appeal", json={}, headers=auth(bo)).json()
    assert client.post(f"/v1/moderation/appeals/{ap['id']}/decide", json={"overturn": True}, headers=auth(other, STAFF)).status_code == 200
    db.expire_all()
    assert db.get(SIResponse, r.id).text == "You are a fraud"


def test_only_parts_of_what_was_reported_only_staff_and_not_after_a_decision(client, db, make_user):
    ada, bo, member, staff = (make_user() for _ in range(4))
    d, r = _record(db, ada, bo)
    _, foreign = _record(db, ada, bo)
    rid = _report(client, member, f"settleit:record:{d.id}").json()["id"]
    url = f"/v1/moderation/queue/{rid}/part"
    ref = f"settleit:response:{r.id}"
    assert client.post(url, json={"target_id": ref}, headers=auth(member)).status_code == 403
    for wrong in (f"settleit:response:{foreign.id}", f"settleit:record:{d.id}", "nonsense"):
        assert client.post(url, json={"target_id": wrong}, headers=auth(staff, STAFF)).status_code == 404
    _resolve(client, staff, rid, "suspend")
    assert client.post(url, json={"target_id": ref}, headers=auth(staff, STAFF)).status_code == 400  # waits for the second person
    _resolve(client, staff, rid, "dismiss")
    assert client.post(url, json={"target_id": ref}, headers=auth(staff, STAFF)).status_code == 409


def test_the_name_behind_unsigned_words_stays_out_of_parts_and_log(client, db, make_user):
    asker, expert, staff = (make_user() for _ in range(3))
    q = _fill(Escalation, ("question",), asker.id)
    q.requester_id = asker.id
    db.add(q)
    db.flush()
    a = _fill(Answer, ("text",), expert.id)
    a.escalation_id, a.responder_id = q.id, expert.id
    db.add(a)
    db.commit()
    rid = _report(client, expert, f"secondopinion:question:{q.id}").json()["id"]
    part = _content(client, staff, rid)["parts"][0]
    assert part["author_name"] and part["author_id"] == expert.id
    client.post(f"/v1/moderation/queue/{rid}/part", json={"target_id": part["target_id"]}, headers=auth(staff, STAFF))
    log = client.get("/v1/moderation/audit", headers=auth(staff, STAFF))
    assert any(x["action"] == "report.point_at" for x in log.json()) and asker.id not in log.text
    assert db.query(AuditLog).filter_by(action="report.point_at").one().detail["before"]["target_user_id"] == asker.id
    assert db.get(Report, rid).target_user_id == expert.id


def test_a_decision_about_unsigned_words_does_not_name_the_author_in_the_log(client, db, make_user):
    asker, member, staff = (make_user() for _ in range(3))
    q = _fill(Escalation, ("question",), asker.id)
    q.requester_id = asker.id
    db.add(q)
    db.commit()
    rid = _report(client, member, f"secondopinion:question:{q.id}").json()["id"]
    assert _resolve(client, staff, rid, "warn").status_code == 200
    log = client.get("/v1/moderation/audit", headers=auth(staff, STAFF))
    assert any(x["action"] == "report.resolve.warn" for x in log.json()) and asker.id not in log.text
