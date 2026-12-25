"""Votes: what is frozen when one opens, how it is counted, and what happens when it cannot be carried out."""
import pytest

from agora.core.errors import Conflict
from agora.modules.coopmodel import votes
from agora.modules.coopmodel.models import CMCoop, CMDecision, CMRound
from agora.modules.governance import service as govsvc


@pytest.fixture
def weighted(coop, fake_place):
    coop.found(voting_weights="contribution").join(1).join(2)
    coop.add_data(0, 900)
    coop.add_data(1, 100)
    return coop


def test_the_biggest_contributor_can_outweigh_the_heads(weighted):
    d = weighted.cast(weighted.propose(1, "start_round"), {0: "no", 1: "yes", 2: "yes"})
    assert d.status == "not_applied" and "contribution-weighted" in d.outcome
    assert weighted.get(0, f"/coops/{weighted.id}/rounds") == []


def test_heads_still_matter_when_units_agree(weighted):
    assert weighted.cast(weighted.propose(0, "start_round"), {0: "yes", 1: "no", 2: "no"}).status == "rejected"


def test_a_group_without_data_has_no_weight_once_somebody_has(weighted):
    d = weighted.cast(weighted.propose(2, "start_round"), {1: "abstain", 2: "yes"})
    assert d.status == "not_applied"  # one yes by heads, nothing by units


def test_before_anyone_has_data_every_group_counts_the_same(coop):
    coop.found(voting_weights="contribution").join(1)  # join(1) itself passed without any data
    assert len(coop.reps()) == 2


def test_data_added_during_a_vote_changes_neither_weights_nor_the_round(weighted):
    p = weighted.propose(1, "start_round")
    weighted.add_data(1, 10**6, "late")
    assert weighted.cast(p, {0: "no", 1: "yes", 2: "yes"}).status == "not_applied"
    p = weighted.propose(0, "start_round")
    weighted.add_data(2, 5, "later still")
    d = weighted.cast(p, {0: "yes", 1: "yes", 2: "yes"})
    assert weighted.db.get(CMRound, d.result["round_id"]).weights == {
        weighted.groups[0].id: 900, weighted.groups[1].id: 100 + 10**6}


def test_two_thirds_and_quorum_are_counted_by_group():
    class M:
        def __init__(self, g):
            self.group_id = g

    d = CMDecision(action="start_round", voters={"u1": "a", "u2": "b", "u3": "c"}, units={"a": 6, "b": 3, "c": 1}, proposal_id="p")
    coop = CMCoop(id="c", rulebook={"voting_weights": "contribution"})

    def passes(choices, rules):
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(votes.access, "members", lambda *_a, **_k: [M("a"), M("b"), M("c")])
            mp.setattr(votes, "_choices", lambda *_a: choices)
            try:
                votes._count(None, coop, d, rules)
            except Exception:  # noqa: BLE001
                return False
            return True

    assert passes({"a": "yes", "b": "no", "c": "yes"}, {"threshold": "two_thirds"})  # 7 of 10
    assert not passes({"a": "yes", "b": "no", "c": "no"}, {"threshold": "two_thirds"})  # 6 of 10
    assert not passes({"a": "yes"}, {"quorum": 0.5})  # one group of three
    assert not passes({"a": "yes", "b": "yes"}, {"quorum": 0.5, "threshold": "unanimous"})
    assert not passes({"a": "abstain", "b": "abstain", "c": "abstain"}, {"quorum": 0.5, "threshold": "two_thirds"})


def test_everything_wrong_is_said_before_the_vote_opens(pool):
    v = pool.model()
    for action, payload in (("admit_member", {"member_id": "no"}), ("release_model", {"version_id": "no"}), ("release_model", {}),
                            ("license_outsider", {"version_id": v["id"], "licensee": "x", "terms": "y"}),
                            ("distribute_revenue", {"version_id": v["id"], "amount_minor": 5}), ("end_license", {}),
                            ("change_rulebook", {"rulebook": {}}), ("sell_everything", {})):
        pool.propose(0, action, 400, **payload)
    pool.decide(0, "release_model", version_id=v["id"])
    ok = {"version_id": v["id"]}
    for bad in ({"amount_minor": "12"}, {"amount_minor": 0}, {"amount_minor": 2**31}, {"amount_minor": 5, "currency": "DOLLARS"}):
        pool.propose(0, "distribute_revenue", 400, **ok, **bad)
    pool.propose(0, "license_outsider", 400, **ok, licensee=" ", terms="t")
    assert pool.get(0, f"/coops/{pool.id}/decisions")[0]["status"] == "applied"


def test_one_open_vote_per_subject(pool):
    p = pool.propose(0, "start_round")
    pool.propose(1, "start_round", 409)
    pool.post(1, f"/coops/{pool.id}/decisions/{p['decision_id']}/withdraw", code=403)
    pool.post(0, f"/coops/{pool.id}/decisions/{p['decision_id']}/withdraw", code=200)
    with pytest.raises(Conflict, match="voting is closed"):  # governance closed it too
        pool.cast(p, {0: "yes", 1: "yes", 2: "yes"})
    pool.db.rollback()
    assert pool.decision(p["decision_id"]).status == "withdrawn" and pool.get(0, f"/coops/{pool.id}/rounds") == []
    pool.propose(1, "start_round")


def test_a_passed_vote_runs_once(pool, db):
    p = pool.propose(0, "start_round")
    pool.cast(p, {0: "yes", 1: "yes", 2: "yes"})
    prop = govsvc.get_proposal(db, p["id"])
    prop.status = "open"  # as if a second worker closed the same vote
    govsvc.close_proposal(db, prop)
    db.commit()
    assert len(pool.get(0, f"/coops/{pool.id}/rounds")) == 1


def test_a_vote_that_cannot_be_carried_out_leaves_nothing_behind_and_says_why(pool, fake_place, monkeypatch):
    from agora.core.errors import Conflict

    p = pool.propose(0, "start_round")

    def refuse(*_a):
        raise Conflict("No training location is set up: the server is off")

    monkeypatch.setattr(fake_place, "plan", refuse)
    d = pool.cast(p, {0: "yes", 1: "yes", 2: "yes"})
    assert d.status == "not_applied" and d.outcome.endswith("the server is off")
    assert pool.get(0, f"/coops/{pool.id}/rounds") == []
    seen = pool.get(1, f"/coops/{pool.id}/decisions")[0]
    assert seen["outcome"] == d.outcome and seen["tally"] == {"yes": 3, "no": 0, "abstain": 0, "eligible": 3}


def test_no_running_totals_while_a_vote_is_open(pool, db):
    p = pool.propose(0, "start_round")
    govsvc.cast_vote(db, p["id"], pool.users[0].id, "yes")
    mine, other = (pool.get(i, f"/coops/{pool.id}/decisions")[0] for i in (0, 1))
    assert mine["tally"] is None and mine["my_vote"] == "yes" and mine["can_vote"] is False
    assert other["my_vote"] is None and other["can_vote"] is True
    assert {"kind": "vote", "id": p["decision_id"]} in pool.view(1)["todo"]
    assert not [t for t in pool.view(0)["todo"] if t["kind"] == "vote"]


def test_rulebook_changes_need_every_group_and_ask_applicants_again(coop, make_user, db):
    coop.found().join(1)
    m = coop.post(2, f"/coops/{coop.id}/applications", {"group_id": coop.groups[2].id}, 201).json()["member_id"]
    new = {"ownership_basis": "equal", "exit": {"notice_days": 5}}
    p = coop.propose(0, "change_rulebook", rulebook=new)
    assert "every member group" in coop.cast(p, {0: "yes"}).outcome
    coop.decide(0, "change_rulebook", rulebook=new)
    v = coop.view()
    assert v["rulebook_version"] == 2 and v["rulebook"]["ownership_basis"] == "equal" and v["rulebook"]["exit"]["notice_days"] == 5
    coop.propose(0, "admit_member", 400, member_id=m)  # they agreed to the old one; they are asked to read it again


def test_dissolving_needs_every_group_and_closes_everything(pool):
    rid = pool.round()
    p = pool.propose(1, "dissolve")
    pool.cast(p, {0: "yes", 1: "yes"})
    assert pool.view()["status"] == "active"
    pool.decide(1, "dissolve")
    v = pool.view(2)  # members can still read
    assert v["status"] == "closed" and v["todo"] == []
    assert next(r for r in pool.get(0, f"/coops/{pool.id}/rounds") if r["id"] == rid)["status"] == "cancelled"
    pool.propose(0, "start_round", 409)
    pool.post(0, f"/coops/{pool.id}/leave", {"group_id": pool.groups[0].id}, 409)


def test_votes_that_ended_while_the_flag_was_off_are_answered(pool, monkeypatch):
    p = pool.propose(0, "start_round")
    monkeypatch.setenv("AGORA_FLAG_COOPMODEL", "0")
    assert pool.cast(p, {0: "yes", 1: "yes", 2: "yes"}).status == "open"
    monkeypatch.setenv("AGORA_FLAG_COOPMODEL", "1")
    pool.view()
    assert pool.decision(p["decision_id"]).status == "not_applied"
    pool.propose(0, "start_round")


def test_alerts_open_the_part_of_the_co_op_where_they_are_dealt_with(coop, db):
    from sqlalchemy import select

    from agora.modules.notifications.models import NotificationItem
    from agora.modules.requests.models import Connection

    coop.found()
    x, y = sorted(u.id for u in coop.users[:2])
    db.add(Connection(user_a=x, user_b=y))
    coop.post(0, f"/coops/{coop.id}/invites", {"user_id": coop.users[1].id}, 201)
    coop.join(1)

    def links(i):
        rows = db.execute(select(NotificationItem).where(NotificationItem.user_id == coop.users[i].id)).scalars()
        return {n.kind: n.data.get("link") for n in rows if n.kind.startswith("coopmodel.")}

    assert links(1)["coopmodel.invited"] == "/co-op-model"  # may not open the co-op yet
    assert links(1)["coopmodel.admitted"] == f"/co-op-model?coop={coop.id}"
    assert links(0)["coopmodel.application"] == f"/co-op-model?coop={coop.id}&tab=members"
    assert links(0)["coopmodel.decided"] == f"/co-op-model?coop={coop.id}&tab=votes"
