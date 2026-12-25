"""Nobody sees another lab's data before release, the proposer included; release needs enough labs."""
from agora.core import groups
from agora.modules.manyhands import api as mh_api
from agora.modules.moderation import service as moderation


def test_one_lab_out_of_many_places_never_releases(study):
    s = study.freeze().signed(0).returned(0)
    assert s.get(s.prop, "results").status_code == 403
    assert s.post(s.prop, "release").status_code == 409
    assert mh_api.release_due(s.db) == 0


def test_too_few_labs_at_the_deadline_stays_sealed_and_tells_the_proposer_once(study, db):
    s = study.freeze().signed(0, 1).returned(0)
    s.overdue()
    assert mh_api.release_due(db) == 0 and mh_api.release_due(db) == 0
    db.commit()
    assert s.get(s.prop, "results").status_code == 403
    assert "1 of the 2" in s.get(s.prop).json()["release_reason"]
    from agora.core.models import EventLog

    told = [e for e in db.query(EventLog).filter_by(type="notify") if e.payload["kind"] == "manyhands.too_few"]
    assert len(told) == 1


def test_cancel_of_an_understaffed_study_never_unseals(study):
    s = study.freeze().signed(0, 1).returned(0)
    assert s.post(s.prop, "cancel", {"reason": "not enough labs"}).status_code == 200
    assert s.get(s.prop, "results").status_code == 409
    assert s.post(s.prop, "release").status_code == 409
    assert s.submit(1).status_code == 409
    assert s.join(2).status_code in (404, 409)
    assert s.get(s.make_user("Stranger")).status_code == 404  # cancelled: only those taking part


def test_due_results_cannot_be_withheld_by_cancel_or_deadline(study):
    s = study.freeze().signed(0, 1).returned(0, 1)
    s.overdue()
    assert s.post(s.prop, "cancel").status_code == 409
    assert s.post(s.prop, "deadline", {"deadline": "2099-01-01T00:00:00Z"}).status_code == 409


def test_proposer_cannot_be_inside_a_lab_and_so_cannot_read_rows(study, db):
    s = study.freeze()
    _, g = s.labs[0]
    groups.add_member(db, g.id, s.prop.id)
    db.commit()
    assert s.join(0).status_code == 409
    # joining the lab group after it signed gives the proposer nothing either
    _, g1 = s.labs[1]
    s.signed(1).returned(1)
    groups.add_member(db, g1.id, s.prop.id)
    db.commit()
    assert s.get(s.prop, "submissions/mine").status_code == 404


def test_only_the_signer_sees_rows_before_release(study, db):
    s = study.freeze()
    u, g = s.labs[0]
    mate = s.make_user("Mate")
    groups.add_member(db, g.id, mate.id)
    db.commit()
    s.signed(0).returned(0)
    assert s.get(u, "submissions/mine").json()["rows"]
    seen = s.get(mate, "submissions/mine").json()
    assert seen["rows"] is None and seen["sha256"]
    assert s.submit(0, user=mate).status_code == 403
    assert s.post(mate, "dropout").status_code == 403


def test_a_person_who_left_the_lab_can_no_longer_submit_and_another_member_takes_over(study, db):
    s = study.freeze()
    u, g = s.labs[0]
    mate = s.make_user("Mate")
    groups.add_member(db, g.id, mate.id)
    db.commit()
    s.signed(0)
    groups.remove_member(db, g.id, u.id)
    db.commit()
    assert s.submit(0).status_code in (403, 404)
    assert s.get(mate).json()["you"]["needs_signer"] is True
    assert s.join(0, user=mate).status_code == 201
    assert s.submit(0, user=mate).status_code == 201
    assert len(s.get(s.prop, "labs").json()) == 1


def test_labs_without_pooled_data_do_not_see_results(study):
    s = study.freeze().signed(0, 1, 2, 3).returned(0, 1)
    assert s.post(s.labs[2][0], "dropout").status_code == 200
    s.overdue()
    assert s.get(s.prop, "results").status_code == 200
    assert s.get(s.labs[0][0], "results").status_code == 200
    assert s.get(s.labs[2][0], "results").status_code == 403  # dropped
    assert s.get(s.labs[3][0], "results").status_code == 403  # missed the deadline
    assert s.get(s.make_user("Stranger"), "results").status_code == 404
    assert {x["status"] for x in s.get(s.prop, "labs").json()} == {"submitted", "dropped", "missed"}


def test_blocked_people_get_the_same_404_and_do_not_see_it_listed(study, db):
    s = study.freeze()
    u, _ = s.labs[0]
    moderation.block(db, s.prop.id, u.id)
    db.commit()
    assert s.get(u).status_code == 404 and s.join(0).status_code == 404
    assert s.get(u).json() == s.client.get("/v1/manyhands/studies/nope", headers={"Authorization": f"Bearer dev:{u.id}"}).json()
    assert s.client.get("/v1/manyhands/studies", headers={"Authorization": f"Bearer dev:{u.id}"}).json() == []


def test_ai_agents_cannot_write(study):
    s = study.freeze()
    bot = s.make_user("Bot", is_agent=True)
    for tail in ("join", "submissions", "submissions/check", "dropout", "cancel", "close-signups", "retry", "ethics"):
        assert s.post(bot, tail).status_code in (403, 422), tail
    assert s.client.post("/v1/manyhands/studies", json={"title": "t"}, headers={"Authorization": f"Bearer dev:{bot.id}"}).status_code == 403


def test_other_people_cannot_run_the_proposers_actions(study):
    s = study.freeze().signed(0)
    for tail in ("freeze", "close-signups", "reopen-signups", "cancel", "release", "retry", "recruit"):
        assert s.post(s.labs[0][0], tail).status_code == 404, tail
    assert s.post(s.labs[0][0], "deadline", {"deadline": "2099-01-01T00:00:00Z"}).status_code == 404
    assert s.client.delete(s.url(), headers={"Authorization": f"Bearer dev:{s.labs[0][0].id}"}).status_code == 404


def test_a_lab_can_replace_a_departed_signer_after_sign_ups_close_and_after_a_short_deadline(study, db):
    s = study.freeze(target_labs=2)
    u, g = s.labs[0]
    mate = s.make_user("Mate")
    groups.add_member(db, g.id, mate.id)
    db.commit()
    s.signed(0, 1)
    assert s.post(s.prop, "close-signups").status_code == 200
    s.overdue()
    groups.remove_member(db, g.id, u.id)
    db.commit()
    assert s.join(0, user=mate).status_code == 201
    assert s.submit(0, user=mate).status_code == 201
    assert s.join(2).status_code == 409  # but no new lab gets in
