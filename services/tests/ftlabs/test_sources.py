"""Data sources: permission, withdrawal, people leaving."""
from sqlalchemy import select

from agora.core import events
from agora.core.groups import add_member, remove_member
from agora.modules.ftlabs import api
from agora.modules.ftlabs.models import DataSource
from tests.conftest import auth


def test_licence_and_permission_are_required(w):
    from tests.ftlabs.helpers import SOURCE

    w.request()
    post = lambda **kw: w.post(f"/engagements/{w.eid}/sources", {**SOURCE, **kw})
    assert post(consent_basis="  ").status_code == 400
    assert post(licence="gpl").status_code == 400
    assert post(licence="other").status_code == 400 and post(licence="other", licence_note="From the archive").status_code == 200
    assert post(descriptor={"kind": "x"}).status_code == 400  # no name
    assert post(sha256="z" * 64).status_code == 422
    assert w.post(f"/engagements/{w.eid}/sources", SOURCE, w.staff).status_code == 403


def test_withdrawal_removes_the_models_made_from_it(w):
    w.trained()
    w.ok(w.accept())
    r = w.ok(w.post(f"/sources/{w.src['id']}/withdraw"))
    assert r["status"] == "withdrawn"
    d = w.detail()
    assert d["status"] == "agreed" and d["accepted"] is None
    assert d["jobs"][0]["status"] == "removed" and "withdrawn" in d["jobs"][0]["failure"] and d["jobs"][0]["result"] == {}
    assert w.post(f"/engagements/{w.eid}/handover").status_code == 409
    assert w.post(f"/engagements/{w.eid}/jobs", {}, w.staff).status_code == 409  # nothing left to train on
    assert w.post(f"/engagements/{w.eid}/sources/{w.src['id']}/confirm", {"consent_basis": "again"}).status_code == 409


def test_withdrawal_stops_a_running_job(w):
    w.agreed()
    w.train()
    w.work()
    w.ok(w.post(f"/sources/{w.src['id']}/withdraw"))
    assert w.detail()["jobs"][0]["stopping"]
    assert w.work(10)["cancelled"] == 1
    d = w.detail()
    assert d["jobs"][0]["status"] == "cancelled" and d["status"] == "agreed"


def test_someone_who_left_can_still_withdraw_and_others_must_confirm(w, db):
    helper = w.make_user("Hana Helper")
    add_member(db, w.group.id, helper.id)
    db.commit()
    w.request()
    w.plan()
    w.ok(w.agree())
    from tests.ftlabs.helpers import SOURCE

    h = auth(helper)
    a = w.ok(w.post(f"/engagements/{w.eid}/sources", SOURCE, h))
    b = w.ok(w.post(f"/engagements/{w.eid}/sources", SOURCE, h))
    other = w.make_user("Olu Other")
    add_member(db, w.group.id, other.id)
    remove_member(db, w.group.id, helper.id)
    db.commit()
    assert {s["status"] for s in w.detail()["sources"]} == {"needs_confirm"}
    assert w.post(f"/engagements/{w.eid}/jobs", {}, w.staff).status_code == 409
    assert w.get(f"/engagements/{w.eid}", h).status_code == 404
    assert len(w.ok(w.get("/my-sources", h))) == 2
    assert w.post(f"/sources/{a['id']}/withdraw", {}, auth(other)).status_code == 403
    assert w.post(f"/sources/{a['id']}/withdraw", {}, w.out_h).status_code == 404
    w.ok(w.post(f"/sources/{a['id']}/withdraw", {}, h))
    w.ok(w.post(f"/engagements/{w.eid}/sources/{b['id']}/confirm", {"consent_basis": "The group owns it"}))
    assert [s["status"] for s in w.detail()["sources"]] == ["withdrawn", "active"]
    assert w.train()["source_ids"] == [b["id"]]


def test_moving_the_training_asks_for_permission_again(w):
    w.agreed()
    w.plan(training_location="agora_managed")
    w.ok(w.agree())
    assert w.detail()["sources"][0]["status"] == "needs_confirm"
    w.ok(w.post(f"/engagements/{w.eid}/sources/{w.src['id']}/confirm", {"consent_basis": "Also fine there"}))
    assert w.detail()["sources"][0]["status"] == "active"


def test_account_deletion_keeps_the_record_without_the_person(w, db):
    w.agreed()
    out = api.export_user_data(db, w.member.id)
    assert out["data_sources"][0]["consent"]["basis"] == "lab-generated" and out["actions"]
    events.publish(db, "user.deleted", {"user_id": w.member.id})
    db.commit()
    db.expire_all()
    s = db.scalars(select(DataSource)).one()
    assert (s.added_by, s.confirmed_by, s.consent["by"], s.status) == ("deleted", "deleted", "deleted", "needs_confirm")
    assert s.consent["basis"] == "lab-generated"
