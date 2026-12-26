"""Leaving, closing, and people who come and go."""
from datetime import timedelta

import pytest

from agora.core import groups
from agora.core.ids import utcnow
from agora.modules.coopmodel import api, exits
from agora.modules.coopmodel.models import CMCoop, CMMember
from agora.modules.groups import service as groups_service


def _leave(coop, i, code=200):
    return coop.post(i, f"/coops/{coop.id}/leave", {"group_id": coop.groups[i].id}, code)


def _version(coop, i=0):
    return coop.get(i, f"/coops/{coop.id}/versions")[0]


def test_a_released_share_is_kept_and_stays_visible_to_the_group_that_left(pool):
    v = pool.model()
    pool.decide(0, "release_model", version_id=v["id"])
    out = _leave(pool, 2).json()
    assert out["reregistered_versions"] == [] and out["left"] == pool.groups[2].id
    assert _version(pool)["shares_bps"][pool.groups[2].id] == 5000
    pool.decide(0, "distribute_revenue", version_id=v["id"], amount_minor=1000)
    kept = pool.get(2, "/shares/mine")[0]
    assert kept["versions"][0]["share_bps"] == 5000 and kept["income"] == [{"period": "", "currency": "USD", "amount_minor": 450}]
    assert pool.groups[0].id not in str(kept) and pool.get(0, "/shares/mine") == []


def test_the_reserve_agreed_at_release_binds_the_groups_that_stay(pool):
    """Otherwise the groups that stay could vote everything into the reserve and leave nothing for the one that left."""
    v = pool.model()
    pool.decide(0, "release_model", version_id=v["id"])
    _leave(pool, 2)
    pool.decide(0, "change_rulebook", rulebook={"revenue_split_bps": {"reserve": 10000}})
    s = pool.post(0, f"/coops/{pool.id}/revenue/preview", {"amount_minor": 1000, "version_id": v["id"]}, 200).json()
    assert s["reserve_minor"] == 100


def test_shares_are_redistributed_when_the_rulebook_says_so(coop, fake_place):
    coop.found(exit={"notice_days": 0, "retain_released_shares": False}, ownership_basis="equal").join(1).join(2)
    for i in range(3):
        coop.add_data(i, 10 + i)
    v = coop.model()
    coop.decide(0, "release_model", version_id=v["id"])
    assert _leave(coop, 1).json()["reregistered_versions"] == [v["id"]]
    now = _version(coop)
    assert now["shares_bps"] == {coop.groups[0].id: 5000, coop.groups[2].id: 5000} and now["shares_total_bps"] == 10000
    assert now["register_history"][-1]["event"] == "member_exit"


def test_a_model_from_the_leavers_data_alone_can_no_longer_be_released(coop, fake_place):
    coop.found(exit={"notice_days": 0}).join(1)
    coop.add_data(1)
    p = coop.propose(1, "start_round")
    rid = coop.cast(p, {0: "yes", 1: "yes"}).result["round_id"]
    from tests.coopmodel.conftest import sha
    coop.post(1, f"/rounds/{rid}/complete", {"model_sha256": sha("m"), "note": "n"}, 201)
    v = coop.post(0, f"/rounds/{rid}/confirm", {"model_sha256": sha("m")}, 200).json()["version"]
    _leave(coop, 1)
    assert _version(coop)["status"] == "withdrawn"
    coop.propose(0, "release_model", 400, version_id=v["id"])


def test_notice_takes_data_out_at_once_and_the_seat_later(coop, fake_place, db):
    coop.found(exit={"notice_days": 10}).join(1)
    coop.add_data(0)
    coop.add_data(1)
    out = _leave(coop, 1).json()
    assert out["left"] is None and out["notice_days"] == 10
    _leave(coop, 1, 409)
    assert [m["units"] for m in coop.view(1)["members"]] == [100, 0]
    coop.post(1, f"/coops/{coop.id}/contributions", {"group_id": coop.groups[1].id, "name": "x", "sha256": "a" * 64,
                                                     "descriptor": {"rights": "r"}}, 409)
    coop.post(1, f"/coops/{coop.id}/stay", {"group_id": coop.groups[1].id}, 200)
    _leave(coop, 1)
    assert exits.finish_due(db) == 0
    db.query(CMMember).filter_by(group_id=coop.groups[1].id).one().leaving_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert api.PERIODIC_JOBS[0][1](db) == 1
    db.commit()
    coop.get(1, f"/coops/{coop.id}", 404)
    assert not groups.is_member(db, db.get(CMCoop, coop.id).council_group_id, coop.users[1].id)


def test_purge_asks_every_remaining_group(coop, fake_place):
    coop.found(exit={"notice_days": 0, "data_policy": "purge_request"}).join(1).join(2)
    coop.add_data(1, 5, "secret set")
    assert _leave(coop, 1).json()["purge_requested"] is True
    p = coop.get(0, f"/coops/{coop.id}/purges")[0]
    assert p["items"][0]["name"] == "secret set" and len(p["waiting"]) == 2
    assert {"kind": "delete_copies", "id": p["id"]} in coop.view(0)["todo"]
    coop.post(1, f"/purges/{p['id']}/confirm", code=404)
    coop.post(0, f"/purges/{p['id']}/confirm", code=200)
    coop.post(0, f"/purges/{p['id']}/confirm", code=409)
    assert coop.get(1, "/shares/mine")[0]["copies"] == [{"answered": 1, "waiting": 1}]
    _leave(coop, 2)  # it cannot answer any more: nobody waits for ever
    assert coop.get(0, f"/coops/{coop.id}/purges")[0]["waiting"] == []


def test_the_last_group_leaving_closes_the_coop(coop):
    coop.found()
    out = _leave(coop, 0).json()
    assert out["coop_status"] == "closed" and out["left"]
    coop.post(1, f"/coops/{coop.id}/applications", {"group_id": coop.groups[1].id}, 409)


def test_a_group_can_come_back(pool):
    _leave(pool, 2)
    pool.join(2)
    pool.add_data(2, 7, "data-2-200")  # the withdrawn file can be listed again
    assert len(pool.reps()) == 3


def test_an_archived_group_is_out_at_once(pool, db):
    groups_service.archive(db, pool.groups[2])
    db.commit()
    ms = {m["group_id"]: m["status"] for m in pool.view()["members"]}
    assert ms[pool.groups[2].id] == "left"
    assert all(c["status"] == "withdrawn" for c in pool.get(0, f"/coops/{pool.id}/contributions")
               if c["group_id"] == pool.groups[2].id)


@pytest.mark.parametrize("where", ["group", "council"])
def test_a_representative_who_leaves_empties_the_seat(pool, make_user, db, where):
    council = db.get(CMCoop, pool.id).council_group_id
    boss, mate = make_user("Boss"), make_user("Mate")
    groups.add_member(db, pool.groups[1].id, boss.id, role="admin")
    groups.add_member(db, pool.groups[1].id, mate.id)
    db.commit()
    rep = pool.users[1]
    p = pool.propose(1, "start_round")
    groups.remove_member(db, pool.groups[1].id if where == "group" else council, rep.id)
    db.commit()
    assert not groups.is_member(db, council, rep.id)
    seat = next(g for g in pool.view(boss)["my_groups"])
    assert seat["seat_empty"] and not seat["is_representative"]
    assert pool.view(boss)["todo"] == [{"kind": "representative", "id": pool.groups[1].id}]
    pool.post(boss, f"/coops/{pool.id}/proposals", {"action": "start_round"}, 403)
    if where == "group":
        pool.get(1, f"/coops/{pool.id}", 404)
    path = f"/coops/{pool.id}/representative"
    pool.post(mate, path, {"group_id": pool.groups[1].id, "user_id": mate.id}, 404)
    pool.post(boss, path, {"group_id": pool.groups[1].id, "user_id": pool.users[0].id}, 404)
    pool.post(boss, path, {"group_id": pool.groups[1].id, "user_id": mate.id}, 200)
    pool.post(mate, f"/coops/{pool.id}/decisions/{p['decision_id']}/withdraw", code=200)
    pool.post(mate, f"/coops/{pool.id}/proposals", {"action": "start_round"}, 201)


def test_replacing_the_representative_moves_the_council_seat(pool, make_user, db):
    council = db.get(CMCoop, pool.id).council_group_id
    mate = make_user("Mate")
    groups.add_member(db, pool.groups[0].id, mate.id)
    pool.post(0, f"/coops/{pool.id}/representative", {"group_id": pool.groups[0].id, "user_id": mate.id}, 200)
    assert groups.is_member(db, council, mate.id) and not groups.is_member(db, council, pool.users[0].id)
    pool.post(0, f"/coops/{pool.id}/proposals", {"action": "start_round"}, 403)
    assert pool.view(0)["my_groups"][0]["is_admin"]  # still reads: they run the group


def test_people_are_told_when_they_must_act(coop, fake_place, db):
    from agora.modules.notifications.models import NotificationItem

    coop.found(exit={"notice_days": 0}).join(1).join(2)
    for i in range(3):
        coop.add_data(i, 10 + i)
    v = coop.model()
    coop.decide(0, "release_model", version_id=v["id"])
    _leave(coop, 2)

    def kinds(i):
        rows = db.query(NotificationItem).filter_by(user_id=coop.users[i].id)
        return {r.kind.removeprefix("coopmodel.") for r in rows if r.kind.startswith("coopmodel.")}

    assert {"application", "check_data", "decided", "data_checked", "model_recorded", "member_left"} <= kinds(0)
    assert {"admitted", "check_model", "member_left"} <= kinds(1)
