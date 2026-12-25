"""Who gets in, who sees what, and data entries."""
import pytest

from agora.core import groups
from agora.modules.coopmodel.models import CMCoop, CMMember
from agora.modules.governance import api as gov
from agora.modules.governance import service as govsvc
from tests.conftest import auth
from tests.coopmodel.conftest import sha


def _block(db, a, b):
    from agora.modules.moderation.models import Block

    db.add(Block(blocker_id=a.id, blocked_id=b.id))
    db.commit()


def _connect(db, a, b):
    from agora.modules.requests.models import Connection

    x, y = sorted((a.id, b.id))
    db.add(Connection(user_a=x, user_b=y))
    db.commit()


READS = ("", "/applications", "/invites", "/decisions", "/contributions", "/purges", "/locations", "/rounds", "/versions",
         "/licenses", "/statements")


def test_outsiders_and_former_members_see_nothing(pool, make_user):
    stranger = make_user("Stranger")
    pool.post(2, f"/coops/{pool.id}/leave", {"group_id": pool.groups[2].id}, 200)
    for path in READS:
        real = pool.client.get(f"/v1/coopmodel/coops/{pool.id}{path}", headers=auth(stranger))
        none = pool.client.get(f"/v1/coopmodel/coops/nope{path}", headers=auth(stranger))
        assert (real.status_code, real.json()) == (none.status_code, none.json()) == (404, {"detail": "co-op not found"})
        pool.get(2, f"/coops/{pool.id}{path}", 404)
        pool.get(1, f"/coops/{pool.id}{path}")


def test_writes_by_strangers_do_not_tell_a_real_id_from_a_wrong_one(pool, make_user):
    s = make_user("Stranger")
    c = pool.get(0, f"/coops/{pool.id}/contributions")[0]["id"]
    rid = pool.round()
    for path, body in ((f"/contributions/{c}/withdraw", {}), (f"/contributions/{c}/check", {"accept": True}),
                       (f"/rounds/{rid}/complete", {"model_sha256": "x"}), (f"/rounds/{rid}/cancel", {"reason": "x"})):
        real, none = pool.post(s, path, body), pool.post(s, path.replace(c, "no").replace(rid, "no"), body)
        assert real.status_code == none.status_code == 404 and real.json() == none.json()


def test_plain_members_get_the_summary_only(pool, make_user, db):
    plain = make_user("Plain")
    groups.add_member(db, pool.groups[1].id, plain.id)
    row = pool.get(plain, "/coops/mine")[0]
    assert row["can_open"] is False and "council_group_id" not in row and len(row["members"]) == 3
    pool.get(plain, f"/coops/{pool.id}", 404)
    # one member cannot pledge the group's data
    pool.post(plain, f"/coops/{pool.id}/contributions", {"group_id": pool.groups[1].id, "name": "x", "sha256": sha("x"),
                                                         "descriptor": {"rights": "r"}}, 404)
    assert pool.get(1, "/coops/mine")[0]["can_open"] is True


def test_someone_added_to_the_council_group_has_no_say(pool, make_user, db):
    """A seat in the council chat is not a seat in the co-op: no reading, no proposing, and votes do not count."""
    guest = make_user("Guest")
    council = db.get(CMCoop, pool.id).council_group_id
    groups.add_member(db, council, guest.id)
    pool.get(guest, f"/coops/{pool.id}", 404)
    pool.post(guest, f"/coops/{pool.id}/proposals", {"action": "dissolve"}, 404)
    p = pool.propose(0, "start_round")
    govsvc.cast_vote(db, p["id"], guest.id, "yes")
    govsvc.cast_vote(db, p["id"], pool.users[0].id, "yes")
    govsvc.cast_vote(db, p["id"], pool.users[1].id, "no")
    govsvc.cast_vote(db, p["id"], pool.users[2].id, "abstain")
    db.commit()
    d = pool.decision(p["decision_id"])  # governance: 2 yes, 1 no = passed; the groups: 1 yes, 1 no = not
    assert d.status == "not_applied" and "did not agree" in d.outcome


def test_nobody_runs_the_council_alone(pool, db):
    council = db.get(CMCoop, pool.id).council_group_id
    assert not [u for u in pool.users if groups.membership(db, council, u.id).role == "admin"]
    r = pool.client.post(f"/v1/governance/groups/{council}/charter", headers=auth(pool.users[0]),
                         json={"template": "standard", "rules": {"quorum": 0}})
    assert r.status_code == 403


def test_a_blocked_applicant_gets_the_answer_for_a_missing_coop(coop, db):
    coop.found()
    _block(db, coop.users[0], coop.users[1])
    r = coop.post(1, f"/coops/{coop.id}/applications", {"group_id": coop.groups[1].id}, 404)
    assert r.json() == coop.post(1, "/coops/nope/applications", {"group_id": coop.groups[1].id}, 404).json()


def test_a_block_made_after_applying_stops_the_admission(coop, db):
    coop.found()
    m = coop.post(1, f"/coops/{coop.id}/applications", {"group_id": coop.groups[1].id}, 201).json()["member_id"]
    p = coop.propose(0, "admit_member", member_id=m)
    _block(db, coop.users[1], coop.users[0])
    d = coop.cast(p, {0: "yes"})
    assert d.status == "not_applied" and db.get(CMMember, m).status == "pending"


def test_invitation_shows_the_agreement_but_not_private_groups(coop, db):
    coop.found()
    coop.post(0, f"/coops/{coop.id}/invites", {"user_id": coop.users[1].id}, 403)  # no contact between them
    _connect(db, coop.users[0], coop.users[1])
    i = coop.post(0, f"/coops/{coop.id}/invites", {"user_id": coop.users[1].id}, 201).json()
    coop.post(0, f"/coops/{coop.id}/invites", {"user_id": coop.users[1].id}, 409)
    seen = coop.get(1, "/invites/mine")[0]
    assert seen["coop"]["rulebook"]["exit"]["notice_days"] == 30 and seen["coop"]["member_count"] == 1
    assert "Lab0" not in str(seen) and coop.groups[0].id not in str(seen)
    coop.post(2, f"/invites/{i['id']}/end", code=404)
    coop.post(1, f"/coops/{coop.id}/applications", {"group_id": coop.groups[1].id, "rulebook_version": 9}, 409)
    coop.post(1, f"/coops/{coop.id}/applications", {"group_id": coop.groups[1].id, "rulebook_version": 1}, 201)
    assert coop.get(1, "/invites/mine") == []
    assert coop.get(1, "/applications/mine")[0]["status"] == "pending"
    a = coop.get(0, f"/coops/{coop.id}/applications")[0]
    assert a["group_name"] == "Lab1" and a["vote_open"] is False


def test_a_refused_group_can_apply_again_and_an_applicant_can_change_its_mind(coop):
    coop.found()
    path, body = f"/coops/{coop.id}/applications", {"group_id": coop.groups[1].id}
    m = coop.post(1, path, body, 201).json()["member_id"]
    coop.post(1, path, body, 409)
    assert coop.cast(coop.propose(0, "admit_member", member_id=m), {0: "no"}).status == "rejected"
    assert coop.get(1, "/applications/mine")[0]["status"] == "declined"
    assert coop.post(1, path, body, 201).json()["member_id"] == m
    coop.post(2, f"/applications/{m}/withdraw", code=404)
    coop.post(1, f"/applications/{m}/withdraw", code=200)
    coop.propose(0, "admit_member", 400, member_id=m)


def test_only_a_group_admin_applies_and_only_for_an_ordinary_open_group(coop, make_user, db):
    coop.found()
    plain = make_user("Plain")
    groups.add_member(db, coop.groups[1].id, plain.id)
    path = f"/coops/{coop.id}/applications"
    coop.post(plain, path, {"group_id": coop.groups[1].id}, 403)
    coop.groups[1].status = "archived"
    coop.post(1, path, {"group_id": coop.groups[1].id}, 409)
    council = groups.create_group(db, "other council", coop.users[2].id, kind="coop")
    coop.post(2, path, {"group_id": council.id}, 400)


def test_one_person_cannot_hold_two_seats(coop, db):
    coop.found()
    second = groups.create_group(db, "Lab0 again", coop.users[0].id)
    coop.post(0, f"/coops/{coop.id}/applications", {"group_id": second.id}, 409)


def test_the_applicant_must_still_run_the_group_when_the_vote_passes(coop, db):
    coop.found()
    m = coop.post(1, f"/coops/{coop.id}/applications", {"group_id": coop.groups[1].id}, 201).json()["member_id"]
    p = coop.propose(0, "admit_member", member_id=m)
    groups.membership(db, coop.groups[1].id, coop.users[1].id).role = "member"
    assert "no longer runs" in coop.cast(p, {0: "yes"}).outcome


# ---- data entries
def test_another_group_must_check_an_entry_before_it_counts(pool):
    c = pool.add_data(1, 10**9, "huge", check=False)
    assert c["status"] == "pending"
    units = {m["group_id"]: m["units"] for m in pool.view()["members"]}
    assert units[pool.groups[1].id] == 100
    pool.post(1, f"/contributions/{c['id']}/check", {"accept": True}, 403)
    assert {"kind": "check_data", "id": c["id"]} in pool.view(0)["todo"]
    pool.post(0, f"/contributions/{c['id']}/check", {"accept": False}, 400)  # a refusal needs a reason
    assert pool.post(0, f"/contributions/{c['id']}/check", {"accept": False, "note": "wrong size"}, 200).json()["status"] == "rejected"
    pool.post(2, f"/contributions/{c['id']}/check", {"accept": True}, 409)
    pool.add_data(1, 50, "huge")  # corrected and listed again


def test_the_same_file_counts_once(pool):
    body = {"group_id": pool.groups[1].id, "name": "copy", "sha256": sha("data-0-100"), "weight": 5, "descriptor": {"rights": "r"}}
    pool.post(1, f"/coops/{pool.id}/contributions", body, 409)


@pytest.mark.parametrize("change,code", [
    ({"weight": 0}, 422), ({"weight": 10**10}, 422), ({"weight": True}, 422), ({"sha256": "zz"}, 400), ({"name": " "}, 400),
    ({"descriptor": {}}, 400), ({"descriptor": {"rights": "r", "rows": [1]}}, 400), ({"descriptor": {"rights": ["r"]}}, 400),
    ({"descriptor": {"rights": "r", "personal_data": "maybe"}}, 400)])
def test_bad_entries_are_refused(coop, change, code):
    coop.found()
    body = {"group_id": coop.groups[0].id, "name": "d", "sha256": sha("d"), "weight": 1, "descriptor": {"rights": "r"}, **change}
    coop.post(0, f"/coops/{coop.id}/contributions", body, code)


def test_you_act_for_your_own_group_only(pool):
    body = {"group_id": pool.groups[0].id, "name": "x", "sha256": sha("x"), "descriptor": {"rights": "r"}}
    pool.post(1, f"/coops/{pool.id}/contributions", body, 403)
    c = pool.get(0, f"/coops/{pool.id}/contributions")[0]
    pool.post(1, f"/contributions/{c['id']}/withdraw", code=403)
    pool.post(1, f"/coops/{pool.id}/leave", {"group_id": pool.groups[0].id}, 403)


def test_lists_are_paged(pool):
    rows = pool.get(0, f"/coops/{pool.id}/contributions?limit=2")
    more = pool.get(0, f"/coops/{pool.id}/contributions?limit=2&offset=2")
    assert len(rows) == 2 and len(more) == 1 and not {r["id"] for r in rows} & {r["id"] for r in more}
    pool.get(0, f"/coops/{pool.id}/contributions?limit=9999", 422)


def test_proposals_opened_around_the_module_do_nothing(pool, db):
    council = db.get(CMCoop, pool.id).council_group_id
    for gid in (council, pool.groups[0].id):
        p = gov.propose(db, gid, pool.users[0].id, "coopmodel_start_round", {"coop_id": pool.id}, "sneaky")
        for uid in groups.member_ids(db, gid):
            govsvc.cast_vote(db, p["id"], uid, "yes")
        assert govsvc.get_proposal(db, p["id"]).handler_result.get("error") == "Forbidden"
    assert pool.get(0, f"/coops/{pool.id}/rounds") == []
