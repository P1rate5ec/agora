"""Finishing a round: who, with what evidence, and what happens when data is withdrawn meanwhile."""
import pytest

from tests.coopmodel.conftest import sha


def done(pool, i, rid, name="m", note="trained on our server", code=201):
    return pool.post(i, f"/rounds/{rid}/complete", {"model_sha256": sha(name), "note": note}, code)


def test_a_second_group_must_hold_the_same_file(pool):
    rid = pool.round()
    done(pool, 0, rid, note="", code=400)
    assert done(pool, 0, rid).json()["version"] is None
    assert pool.get(0, f"/coops/{pool.id}/versions") == []
    done(pool, 1, rid, code=409)
    pool.post(0, f"/rounds/{rid}/confirm", {"model_sha256": sha("m")}, 403)
    pool.post(1, f"/rounds/{rid}/confirm", {"model_sha256": sha("other")}, 409)
    assert {"kind": "check_model", "id": rid} in pool.view(1)["todo"]
    pool.post(1, f"/rounds/{rid}/confirm", {"model_sha256": sha("m").upper()}, 200)
    pool.post(2, f"/rounds/{rid}/confirm", {"model_sha256": sha("m")}, 409)
    assert len(pool.get(0, f"/coops/{pool.id}/versions")) == 1


def test_a_disputed_result_goes_back(pool):
    rid = pool.round()
    done(pool, 0, rid)
    pool.post(1, f"/rounds/{rid}/reopen", {"reason": ""}, 422)
    r = pool.post(1, f"/rounds/{rid}/reopen", {"reason": "we got another file"}, 200).json()["round"]
    assert r["status"] == "planned" and r["reported_sha256"] is None and r["changes"][-1]["reason"] == "we got another file"
    done(pool, 1, rid, "m2")


def test_only_groups_with_data_in_the_round_take_part(coop, fake_place):
    coop.found().join(1).join(2)
    coop.add_data(0)
    coop.add_data(1)
    rid = coop.round()
    done(coop, 2, rid, code=403)
    done(coop, 0, rid)
    coop.post(2, f"/rounds/{rid}/confirm", {"model_sha256": sha("m")}, 403)
    coop.post(1, f"/rounds/{rid}/confirm", {"model_sha256": sha("m")}, 200)


def test_a_single_group_is_marked_as_unchecked(coop, fake_place):
    coop.found()
    coop.add_data(0)
    v = done(coop, 0, coop.round()).json()["version"]
    assert v["evidence"]["kind"] == "single_group" and v["shares_bps"] == {coop.groups[0].id: 10000}


def test_proof_from_the_location_needs_no_second_group(pool, fake_place):
    fake_place.proof = {"kind": "neutral_ground", "export_id": "e"}
    v = done(pool, 0, pool.round(), note="").json()["version"]
    assert v["evidence"] == {"kind": "neutral_ground", "export_id": "e", "simulated": True}


def test_datasets_and_known_models_are_not_new_models(pool):
    pool.model("m")
    rid = pool.round()
    done(pool, 0, rid, "m", code=409)
    done(pool, 0, rid, "data-0-100", code=409)


def test_one_open_round_at_a_time_and_only_its_proposer_cancels(pool):
    rid = pool.round(1)
    pool.propose(0, "start_round", 409)
    pool.post(0, f"/rounds/{rid}/cancel", {"reason": "x"}, 403)
    pool.post(1, f"/rounds/{rid}/cancel", {"reason": "server broke"}, 200)
    done(pool, 1, rid, code=409)
    pool.post(1, f"/coops/{pool.id}/leave", {"group_id": pool.groups[1].id}, 200)
    pool.propose(0, "start_round")


def test_the_others_can_cancel_after_the_proposer_left(pool):
    rid = pool.round(2)
    pool.post(2, f"/coops/{pool.id}/leave", {"group_id": pool.groups[2].id}, 200)
    pool.post(0, f"/rounds/{rid}/cancel", {"reason": "they left"}, 200)


def test_withdrawn_data_leaves_an_approved_round(pool):
    rid = pool.round()
    mine = next(c for c in pool.get(2, f"/coops/{pool.id}/contributions") if c["group_id"] == pool.groups[2].id)
    pool.post(2, f"/contributions/{mine['id']}/withdraw", code=200)
    pool.post(2, f"/contributions/{mine['id']}/withdraw", code=409)
    r = pool.get(0, f"/coops/{pool.id}/rounds")[0]
    assert mine["id"] not in r["contribution_ids"] and pool.groups[2].id not in r["weights"]
    assert r["changes"][0]["event"] == "data_withdrawn" and r["changes"][0]["after_training"] is False
    done(pool, 0, rid)
    v = pool.post(1, f"/rounds/{rid}/confirm", {"model_sha256": sha("m")}, 200).json()["version"]
    assert v["shares_bps"] == {pool.groups[0].id: 5000, pool.groups[1].id: 5000}


def test_data_withdrawn_after_training_keeps_its_share_but_is_noted(pool):
    rid = pool.round()
    done(pool, 0, rid)
    mine = next(c for c in pool.get(2, f"/coops/{pool.id}/contributions") if c["group_id"] == pool.groups[2].id)
    pool.post(2, f"/contributions/{mine['id']}/withdraw", code=200)
    r = pool.get(0, f"/coops/{pool.id}/rounds")[0]
    assert r["changes"][-1]["after_training"] is True and r["weights"][pool.groups[2].id] == 200


def test_a_round_with_no_data_left_is_cancelled(coop, fake_place):
    coop.found().join(1)
    c = coop.add_data(1)
    p = coop.propose(0, "start_round")
    coop.cast(p, {0: "yes", 1: "yes"})
    coop.post(1, f"/contributions/{c['id']}/withdraw", code=200)
    assert coop.get(0, f"/coops/{coop.id}/rounds")[0]["status"] == "cancelled"


def test_data_withdrawn_during_the_vote_is_not_used(pool):
    p = pool.propose(0, "start_round")
    for c in pool.get(0, f"/coops/{pool.id}/contributions"):
        i = [g.id for g in pool.groups].index(c["group_id"])
        pool.post(i, f"/contributions/{c['id']}/withdraw", code=200)
    d = pool.cast(p, {0: "yes", 1: "yes", 2: "yes"})
    assert d.status == "not_applied" and "no checked data" in d.outcome


@pytest.mark.parametrize("bad", ["", "xyz", "a" * 63])
def test_fingerprints_are_checked(pool, bad):
    pool.post(0, f"/rounds/{pool.round()}/complete", {"model_sha256": bad, "note": "n"}, 400)
