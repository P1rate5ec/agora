"""The whole way through, the exact sums, and the module's edges (flag, agents, export, deletion)."""
import random

import pytest

from agora.modules.coopmodel import api, calc
from agora.modules.coopmodel.models import CMContribution, CMDecision, CMMember
from tests.conftest import auth
from tests.coopmodel.conftest import sha


def test_largest_remainder_exact():
    assert calc.ownership_shares("equal", {"a": 5, "b": 5, "c": 5}) == {"a": 3334, "b": 3333, "c": 3333}
    s = calc.ownership_shares("contribution", {"a": 1, "b": 1, "c": 1, "d": 7})
    assert sum(s.values()) == 10000 and s["d"] == 7000 and s["a"] == 1000
    assert calc.redistribute({"a": 5000, "b": 3000, "c": 2000}, "a") == {"b": 6000, "c": 4000}
    assert calc.revenue_lines(10_000, 1000, {"a": 7000, "b": 3000}) == (1000, [
        {"group_id": "a", "share_bps": 7000, "amount_minor": 6300}, {"group_id": "b", "share_bps": 3000, "amount_minor": 2700}])


def test_shares_and_splits_always_add_up():
    rnd = random.Random(7)
    for _ in range(500):
        units = {f"g{i}": rnd.choice((1, 3, 7919, rnd.randint(1, 10**9))) for i in range(rnd.randint(1, 40))}
        shares = calc.ownership_shares(rnd.choice(("equal", "contribution")), units)
        assert sum(shares.values()) == 10_000 and min(shares.values()) >= 0
        amount, reserve_bps = rnd.randint(0, 2_000_000_000), rnd.randint(0, 10_000)
        reserve, lines = calc.revenue_lines(amount, reserve_bps, shares)
        assert reserve + sum(x["amount_minor"] for x in lines) == amount
        while len(shares) > 1:
            shares = calc.redistribute(shares, rnd.choice(sorted(shares)))
            assert sum(shares.values()) == 10_000


def test_the_rest_split_evenly_when_all_were_rounded_to_nothing():
    shares = calc.ownership_shares("contribution", {"big": 10**9, "x": 1, "y": 1})
    assert shares == {"big": 10_000, "x": 0, "y": 0}
    assert calc.redistribute(shares, "big") == {"x": 5000, "y": 5000}
    with pytest.raises(ValueError):
        calc.largest_remainder({"a": -1, "b": 2}, 10)


def test_full_lifecycle(pool, fake_place):
    ids = [g.id for g in pool.groups]
    v = pool.model(by=0, checker=2)
    assert len(fake_place.jobs) == 1 and len(fake_place.jobs[0]["hashes"]) == 3
    assert v["shares_bps"] == {ids[0]: 2500, ids[1]: 2500, ids[2]: 5000} and v["shares_total_bps"] == 10000
    assert v["evidence"] == {"kind": "second_group", "group_id": ids[2], "simulated": True}
    assert pool.decide(0, "release_model", version_id=v["id"])["ip_record_id"]
    prev = pool.post(1, f"/coops/{pool.id}/revenue/preview", {"amount_minor": 10001, "version_id": v["id"]}, 200).json()
    assert prev["reserve_minor"] + sum(x["amount_minor"] for x in prev["lines"]) == 10001
    pool.decide(1, "distribute_revenue", version_id=v["id"], amount_minor=10001, currency="usd", period="2026Q4")
    st = pool.get(0, f"/coops/{pool.id}/statements")[0]
    assert st["lines"] == prev["lines"] and st["statement_only"] and st["currency"] == "USD"
    lic = pool.decide(2, "license_outsider", version_id=v["id"], licensee="BigCo", terms="one year")["license_id"]
    assert pool.get(2, f"/coops/{pool.id}/licenses")[0]["licensee"] == "BigCo"
    pool.decide(0, "end_license", license_id=lic)
    assert pool.get(2, f"/coops/{pool.id}/licenses")[0]["ended"] is True
    # a second round makes a second version
    assert pool.model("model-2")["version"] == 2


def test_registry_failure_is_visible_and_can_be_retried(pool, monkeypatch):
    from agora.modules.ipregistry import api as ipr

    v = pool.model()
    real = ipr.register

    def down(*_a, **_k):
        raise RuntimeError("down")

    monkeypatch.setattr(ipr, "register", down)
    assert pool.decide(0, "release_model", version_id=v["id"])["ip_record_id"] is None
    pool.post(1, f"/versions/{v['id']}/register", code=409)
    monkeypatch.setattr(ipr, "register", real)
    assert pool.post(1, f"/versions/{v['id']}/register", code=200).json()["ip_record_id"]
    pool.post(1, f"/versions/{v['id']}/register", code=409)


def test_agents_and_minors_cannot_act(coop, make_user, db):
    bot = make_user("bot", is_agent=True)
    body = {"group_id": coop.groups[0].id, "name": "x"}
    assert coop.post(bot, "/coops", body).status_code == 403
    coop.users[0].adult_confirmed, coop.users[0].age_checked = False, True
    assert coop.post(0, "/coops", body).status_code == 403


def test_flag_off_returns_404_everywhere(client, coop, monkeypatch):
    from agora.modules.coopmodel.router import router

    monkeypatch.setenv("AGORA_FLAG_COOPMODEL", "0")
    for route in router.routes:
        path = "/v1" + route.path.replace("{", "x").replace("}", "")
        for method in route.methods - {"HEAD"}:
            r = client.request(method, path, headers=auth(coop.users[0]))
            assert r.status_code == 404 and r.json() == {"detail": "feature not enabled"}, path


def test_export_and_deletion(pool, db):
    from agora.core import events

    me = pool.users[1]
    out = api.export_user_data(db, me.id)
    assert out["memberships_as_rep"] and out["contributions"]
    events.publish(db, "user.deleted", {"user_id": me.id})
    db.commit()
    left = api.export_user_data(db, me.id)
    assert not any(v for k, v in left.items() if k != "statement")
    assert all(me.id not in d.voters for d in db.query(CMDecision))
    assert db.query(CMContribution).filter_by(group_id=pool.groups[1].id).one().submitted_by == "deleted"
    m = db.query(CMMember).filter_by(group_id=pool.groups[1].id).one()
    assert m.status == "active" and m.rep_user_id == ""  # the group is still a member; its seat is empty


@pytest.mark.parametrize("bad", [
    {"voting_weights": "money"}, {"nonsense": 1}, {"revenue_split_bps": {"reserve": "ten"}},
    {"revenue_split_bps": {"reserve": 10001}}, {"revenue_split_bps": 5}, {"exit": {"notice_days": -1}},
    {"exit": {"notice_days": True}}, {"exit": {"data_policy": "sell"}}, {"exit": {"retain_released_shares": "yes"}},
    {"licence": "WTFPL"}, {"licence": "custom", "licence_text": " "}])
def test_bad_rulebooks_are_refused(coop, bad):
    coop.post(0, "/coops", {"group_id": coop.groups[0].id, "name": "x", "rulebook": bad}, 400)


def test_api_functions(pool, db):
    v = pool.model()
    assert api.ownership(db, v["id"])["total_bps"] == 10000 and api.ownership(db, "none") is None
    s = api.revenue_statement(db, v["id"], 999)
    assert s["reserve_minor"] + sum(x["amount_minor"] for x in s["lines"]) == 999
    assert sha("model") == v["sha256"]
