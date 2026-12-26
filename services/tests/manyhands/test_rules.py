"""Sealed protocol and terms, ethics, authorship exactly as signed, late labs, deadline, pooling, follow-ups."""
import math
from datetime import timedelta

import pytest

from agora.core import groups
from agora.core.ids import utcnow
from agora.modules.manyhands import api as mh_api
from agora.modules.manyhands import schema as sch
from agora.modules.manyhands.models import MHProtocolVersion


def test_terms_bind_the_protocol_and_stay_as_signed_when_the_deadline_moves(study):
    s = study.freeze().signed(0)
    v = s.view
    assert v["protocol_hash"] in v["terms"] and "At least 2 labs" in v["terms"]
    later = (utcnow() + timedelta(days=30)).isoformat()
    after = s.post(s.prop, "deadline", {"deadline": later}).json()
    assert after["terms"] == v["terms"] and after["terms_hash"] == v["terms_hash"]
    assert after["deadline"] > v["deadline"]
    assert s.post(s.prop, "deadline", {"deadline": v["deadline"]}).status_code == 400  # never earlier
    assert s.row().protocol_hash == s.db.query(MHProtocolVersion).filter_by(study_id=s.sid).one().sha256


def test_authorship_lists_on_time_labs_only_and_thanks_late_ones(study):
    s = study.freeze(authorship_rule="proposer_first_then_submission_order").signed(0, 1, 2).returned(1, 0)
    s.overdue(0)
    assert s.submit(2).json()["late"] is True
    pooled = s.get(s.prop, "results").json()["pooled"]
    assert [a["role"] for a in pooled["authors"]] == ["proposer", "lab", "lab"]
    assert [a["lab"] for a in pooled["authors"][1:]] == ["Lab C", "Lab D"]  # submission order
    assert [a["lab"] for a in pooled["acknowledged"]] == ["Lab B"] and pooled["late_labs"] == ["Lab B"]
    assert pooled["authors"][1]["name"] == "Rep1"


def test_two_labs_with_the_same_name_are_both_pooled(study):
    s = study.freeze()
    twin = s.make_user("Twin")
    g = groups.create_group(s.db, "Lab D", twin.id)
    s.db.commit()
    s.signed(0)
    assert s.join(1, user=twin, group=g).status_code == 201
    s.returned(0, rows=[{"temp_c": 10, "arm": "a"}])
    assert s.submit(rows=[{"temp_c": 30, "arm": "b"}] * 3, user=twin).status_code == 201
    s.overdue()
    pooled = s.get(s.prop, "results").json()["pooled"]
    assert pooled["labs"] == 2 and pooled["rows"] == 4 and set(pooled["per_lab"]) == {"Lab D", "Lab D (2)"}
    t = pooled["fields"]["temp_c"]
    assert t["mean"] == 25 and t["mean_of_lab_means"] == 20 and t["min"] == 10 and t["max"] == 30
    assert math.isclose(t["sd"], 10.0) and pooled["fields"]["arm"]["counts"] == {"a": 1, "b": 3}


def test_ethics_confirmation_is_needed_from_every_lab_when_the_study_says_so(study):
    s = study.freeze(ethics_required=True)
    assert "ethics approval" in s.view["terms"]
    assert s.join(0, ethics={"status": "not_required"}).status_code == 400
    assert s.join(0, ethics={"status": "approved"}).status_code == 400  # needs a reference
    s.signed(0)
    assert s.submit(0).status_code == 409
    assert s.post(s.labs[0][0], "ethics", {"status": "approved", "reference": "REB-12"}).status_code == 200
    assert s.submit(0).status_code == 201
    assert s.post(s.labs[0][0], "ethics", {"status": "pending"}).status_code == 409
    s.signed(1)
    mine = {x["lab_name"]: x for x in s.get(s.labs[1][0], "labs").json()}
    assert mine["Lab D"]["ethics_status"] == "approved" and mine["Lab D"]["ethics_ref"] == ""
    assert s.get(s.prop, "labs").json()[0]["ethics_ref"] == "REB-12"


def test_sign_ups_close_reopen_and_places(study):
    s = study.freeze(target_labs=2).signed(0)
    assert s.post(s.prop, "close-signups").status_code == 409  # fewer than the minimum
    s.signed(1)
    assert s.join(2).status_code == 409  # full
    assert s.post(s.prop, "close-signups").status_code == 200
    assert s.join(2).status_code == 409
    assert s.post(s.prop, "reopen-signups").status_code == 200
    assert s.post(s.labs[0][0], "dropout", {"reason": "no freezer"}).status_code == 200
    assert s.post(s.labs[0][0], "dropout").status_code == 409
    assert s.join(2).status_code == 201  # the place is free again
    assert s.join(0).status_code == 409  # and now taken
    assert s.post(s.labs[2][0], "dropout").status_code == 200
    assert s.join(0).status_code == 201  # a lab that dropped out may come back


def test_one_person_signs_for_one_lab_only(study):
    s = study.freeze()
    u, _ = s.labs[0]
    g = groups.create_group(s.db, "Second lab", u.id)
    s.db.commit()
    s.signed(0)
    assert s.join(1, user=u, group=g).status_code == 409


def test_draft_can_be_deleted_frozen_cannot(study):
    s = study.create()
    auth = {"Authorization": f"Bearer dev:{s.prop.id}"}
    assert s.client.delete(s.url(), headers=auth).status_code == 204
    s.freeze()
    assert s.client.delete(s.url(), headers=auth).status_code == 409


def test_min_labs_and_title_rules(study):
    s = study
    auth = {"Authorization": f"Bearer dev:{s.prop.id}"}
    post = lambda body: s.client.post("/v1/manyhands/studies", json=body, headers=auth).status_code
    assert post({"title": "  "}) == 400
    assert post({"title": "t", "target_labs": 2, "min_labs": 3}) == 400
    s.create()
    assert s.client.patch(s.url(), json={"min_labs": 9}, headers=auth).status_code == 400
    assert s.client.patch(s.url(), json={"title": None}, headers=auth).json()["title"]


def test_times_with_a_zone_are_converted_not_cut(study):
    s = study.create(deadline="2027-03-01T12:00:00+02:00")
    assert s.get(s.prop).json()["deadline"].startswith("2027-03-01T10:00:00")


def test_a_failed_timestamp_is_shown_to_the_proposer_and_can_be_retried(study, monkeypatch):
    from agora.modules.seal import api as seals

    real = seals.seal_hash

    def broken(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(seals, "seal_hash", broken)
    s = study.freeze(target_labs=2).signed(0, 1).returned(0)
    codes = [p["code"] for p in s.get(s.prop).json()["problems"]]
    assert codes[0] == "protocol_seal" and codes[1].startswith("seal:")
    assert "problems" not in s.get(s.labs[0][0]).json()
    monkeypatch.setattr(seals, "seal_hash", real)
    assert s.post(s.prop, "retry").json()["problems"] == []
    assert s.get(s.prop).json()["seal_id"] and s.get(s.labs[0][0], "submissions/mine").json()["seal_id"]


def test_failed_credit_and_draft_are_shown_and_retried_without_doubling(study, monkeypatch):
    from agora.modules.ledger import api as ledger
    from agora.modules.publishing import api as publishing

    s = study
    home = groups.create_group(s.db, "Prop lab", s.prop.id)
    s.db.commit()
    real_log, real_draft = ledger.log_contribution, publishing.create_manuscript_shell

    def broken(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(ledger, "log_contribution", broken)
    monkeypatch.setattr(publishing, "create_manuscript_shell", broken)
    s.freeze(target_labs=2, group_id=home.id).signed(0, 1).returned(0, 1)
    assert s.post(s.prop, "release").status_code == 200
    codes = {p["code"].split(":")[0] for p in s.get(s.prop).json()["problems"]}
    assert codes == {"credit", "draft"} and s.row().status == "released"
    monkeypatch.setattr(ledger, "log_contribution", real_log)
    monkeypatch.setattr(publishing, "create_manuscript_shell", real_draft)
    for _ in range(2):
        assert s.post(s.prop, "retry").json()["problems"] == []
    assert len(ledger.contributions_for(s.db, "project", s.sid)) == 3
    assert s.row().manuscript_id


def test_no_group_means_the_proposer_is_told_there_is_no_draft(study):
    s = study.freeze(target_labs=2).signed(0, 1).returned(0, 1)
    s.post(s.prop, "release")
    assert [p["code"] for p in s.post(s.prop, "retry").json()["problems"]] == ["draft_no_group"]


def test_a_failed_labs_search_says_so(study, monkeypatch):
    from agora.modules.matching import api as matching

    def broken(*a, **k):
        raise RuntimeError("down")

    s = study.freeze()
    monkeypatch.setattr(matching, "search_people", broken)
    assert s.post(s.prop, "recruit").status_code == 503


def test_recruit_names_people_skips_the_invited_and_allows_declining(study, monkeypatch):
    from agora.modules.matching import api as matching

    s = study.freeze()
    u, _ = s.labs[0]
    seen = []

    def search(db, text, exclude_user_ids=(), limit=20, **_):
        seen.append(set(exclude_user_ids))
        return [{"user_id": u.id, "score": 0.9, "why": "method"}]

    monkeypatch.setattr(matching, "search_people", search)
    assert s.post(s.prop, "recruit").json()["invited"][0]["name"] == "Rep0"
    assert s.post(s.prop, "recruit").json()["invited"] == [] and u.id in seen[-1]
    assert s.get(u).json()["you"]["role"] == "invited"
    assert s.post(u, "decline").status_code == 200
    assert s.post(u, "decline").status_code == 404


def test_reminder_before_the_deadline_is_sent_once(study, db):
    study.freeze(deadline=(utcnow() + timedelta(hours=10)).isoformat()).signed(0)
    mh_api.release_due(db)
    mh_api.release_due(db)
    from agora.core.models import EventLog

    assert len([e for e in db.query(EventLog).filter_by(type="notify") if e.payload["kind"] == "manyhands.due_soon"]) == 1


def test_account_deletion(study, db):
    from agora.core import events

    s = study.freeze(target_labs=2).signed(0, 1).returned(0, 1)
    s.post(s.prop, "release")
    events.publish(db, "user.deleted", {"user_id": s.labs[0][0].id})
    events.publish(db, "user.deleted", {"user_id": s.prop.id})
    db.commit()
    row = s.row()
    assert row.status == "released" and row.proposer_id == "deleted"
    assert {a["user_id"] for a in row.pooled["authors"]} == {"deleted", s.labs[1][0].id}
    names = [a["name"] for a in s.get(s.labs[1][0], "results").json()["pooled"]["authors"]]
    assert names.count("Account deleted") == 2
    other = study.create()
    events.publish(db, "user.deleted", {"user_id": other.prop.id})
    db.commit()
    assert other.row() is None  # drafts are deleted outright
    assert mh_api.export_user_data(db, s.labs[0][0].id)["labs"] == []


def test_lists_are_paged(study):
    s = study.freeze()
    first = s.sid
    s.freeze()
    u = s.labs[0][0]
    auth = {"Authorization": f"Bearer dev:{u.id}"}
    one = s.client.get("/v1/manyhands/studies?limit=1", headers=auth).json()
    two = s.client.get("/v1/manyhands/studies?limit=1&offset=1", headers=auth).json()
    assert len(one) == 1 and len(two) == 1 and {one[0]["id"], two[0]["id"]} == {first, s.sid}
    assert "protocol" not in one[0]


@pytest.mark.parametrize("schema", [
    {}, {"fields": {}}, {"fields": {"a": {"type": "date"}}}, {"fields": {" a": {"type": "number"}}},
    {"fields": {"a": {"type": "number", "min": "0"}}}, {"fields": {"a": {"type": "number", "min": 5, "max": 1}}},
    {"fields": {"a": {"type": "string", "max_length": 100000}}}, {"fields": {"a": {"type": "enum", "values": []}}},
    {"fields": {"a": {"type": "enum", "values": ["x", "x"]}}}, {"fields": {"a": {"type": "boolean", "min": 1}}},
    {"fields": {"a": {"type": "number"}, "A": {"type": "number"}}}, {"fields": {"a": {"type": "number"}}, "max_rows": "many"},
    {"fields": {f"f{i}": {"type": "number"} for i in range(101)}},
])
def test_bad_data_formats_are_refused(schema):
    assert sch.check_schema(schema)


def test_row_errors_name_the_row_and_field(study):
    schema = {"fields": {"n": {"type": "integer", "min": 1, "max": 9}, "note": {"type": "string", "max_length": 3, "required": False},
                         "ok": {"type": "boolean"}}, "max_rows": 3}
    rows = [{"n": 1.5, "ok": "yes"}, {"n": True, "note": "long", "ok": True, "x": 1}, {"ok": False}]
    got = {(e["row"], e["field"]) for e in sch.row_errors(schema, rows)}
    assert got == {(1, "n"), (1, "ok"), (2, "n"), (2, "note"), (2, "x"), (3, "n")}
    for bad in (float("nan"), float("inf"), 10**400):
        assert sch.row_errors(schema, [{"n": bad, "ok": True}])
    assert sch.row_errors(schema, [{"n": 1, "ok": True}] * 4)[0]["message"].startswith("too many rows")
    assert sch.row_errors(schema, [])


def test_check_route_validates_without_sealing_and_submit_returns_the_same_errors(study):
    s = study.freeze().signed(0)
    u = s.labs[0][0]
    bad = [{"temp_c": 500, "arm": "a"}]
    r = s.post(u, "submissions/check", {"data": bad}).json()
    assert r["ok"] is False and r["errors"][0]["row"] == 1 and r["errors"][0]["field"] == "temp_c"
    assert s.submit(0, rows=bad).json()["detail"]["errors"] == r["errors"]
    assert s.post(u, "submissions/check", {"data": [{"temp_c": 5, "arm": "b"}]}).json()["ok"] is True
    assert s.get(u, "submissions/mine").status_code == 404


def test_every_authorship_rule_fits_its_column():
    from agora.modules.manyhands.models import MHStudy
    from agora.modules.manyhands.terms import RULES

    assert max(map(len, RULES)) <= MHStudy.__table__.c.authorship_rule.type.length
