"""Split plans when people join, leave, are deleted, or the group is archived; pausing, cancelling, waiving, reminders."""
from datetime import date, timedelta

import pytest

from agora.core import events, groups
from agora.core.ids import utcnow
from agora.core.models import EventLog
from agora.modules.account import service as account
from agora.modules.payments import api, plans, service, splits
from agora.modules.payments import plan_routes as pr
from agora.modules.payments.handlers import apply_plan_proposal
from agora.modules.payments.models import SplitPlan
from tests.payments.helpers import THIS, assert_sound, balance, call, event, group_of, wallet


@pytest.fixture(autouse=True)
def no_vote(monkeypatch):
    monkeypatch.setattr(pr, "charter_requires_vote", lambda db, gid: False)


@pytest.fixture
def lab(db, make_user):
    return group_of(db, make_user)


def _notes(db, kind):
    return [e.payload["user_id"] for e in db.query(EventLog).filter(EventLog.type == "notify") if e.payload["kind"] == kind]


def _shares(db, g):
    db.expire_all()
    return {r.user_id: (r.amount_minor, r.status) for r in splits.contributions(db, g.id, THIS)}


def test_someone_joining_after_the_month_opened_is_not_charged_on_top(db, lab, make_user):
    g, (a, _b, _c) = lab
    plan = splits.create_plan(db, g.id, a.id, "equal", 1000)
    assert splits.open_period(db, plan, THIS) == 3
    d = make_user("Late")
    groups.add_member(db, g.id, d.id)
    db.commit()
    assert splits.open_period(db, plan, THIS) == 0
    assert sum(amount for amount, _s in _shares(db, g).values()) == 1000  # never more than the monthly amount
    assert set(plans.plan_amounts(db, plan).values()) == {250}  # from next month: four equal parts


def test_leaving_cancels_the_ask_and_raises_nobody_elses_share(client, db, lab):
    g, (a, b, c) = lab
    plan = splits.create_plan(db, g.id, a.id, "custom", 1001, shares_bps={a.id: 5000, b.id: 3000, c.id: 2000})
    before = plans.plan_amounts(db, plan)
    splits.open_period(db, plan, THIS)
    groups.remove_member(db, g.id, b.id)
    db.commit()
    assert _shares(db, g)[b.id][1] == "cancelled" and _shares(db, g)[a.id][1] == "open"
    d = plans.plan_dict(db, plan)
    assert d["amounts"] == {a.id: before[a.id], c.id: before[c.id]}
    assert d["uncovered_minor"] == before[b.id] and d["left_member_ids"] == [b.id]
    assert _notes(db, "payments.plan_uncovered") == [a.id]
    # the plan can still be paused, resumed only once fixed, changed, and cancelled
    path = f"/plans/{plan.id}"
    assert call(client, "PATCH", path, a, json={"active": False}).json()["status"] == "paused"
    assert call(client, "PATCH", path, a, json={"active": True}).status_code == 400
    r = call(client, "PATCH", path, a, json={"shares_bps": {a.id: 6000, c.id: 4000}, "active": True})
    assert r.status_code == 200 and r.json()["status"] == "active" and r.json()["uncovered_minor"] == 0


def test_single_payer_gone_plan_can_be_cancelled(client, db, lab):
    g, (a, b, _c) = lab
    plan = splits.create_plan(db, g.id, a.id, "single", 700, payer_user_id=b.id)
    groups.remove_member(db, g.id, b.id)
    db.commit()
    assert splits.open_period(db, plan, THIS) == 0
    db.commit()  # as the worker does: the plan's row lock (Postgres) ends with its transaction
    assert call(client, "DELETE", f"/plans/{plan.id}", a).json() == {"status": "deactivated"}
    row = call(client, "GET", f"/groups/{g.id}/plans", a).json()[0]
    assert row["status"] == "cancelled" and row["next_charge_date"] is None
    assert call(client, "PATCH", f"/plans/{plan.id}", a, json={"active": True}).status_code == 409


def test_cancel_stops_open_shares_pause_does_not(client, db, lab):
    g, (a, b, _c) = lab
    plan = splits.create_plan(db, g.id, a.id, "equal", 900)
    splits.open_period(db, plan, THIS)
    api.credit_wallet(db, wallet(db, "user", b.id), 500, "seed", "s")
    db.commit()
    mine = next(r for r in splits.contributions(db, g.id) if r.user_id == b.id)
    call(client, "PATCH", f"/plans/{plan.id}", a, json={"active": False})
    assert splits.send_reminders(db, THIS) == 0  # nobody is chased for a paused plan
    r = call(client, "POST", f"/contributions/{mine.id}/pay-from-wallet", b)
    assert r.status_code == 200 and r.json()["paid_by"] == b.id  # but a share already asked for can be paid
    assert call(client, "POST", f"/contributions/{mine.id}/pay-from-wallet", b).status_code == 409
    call(client, "DELETE", f"/plans/{plan.id}", a)
    assert sorted(s for _a, s in _shares(db, g).values()) == ["cancelled", "cancelled", "paid"]
    assert balance(db, plan.wallet_id) == 300 and balance(db, wallet(db, "user", b.id)) == 200
    assert_sound(db)


def test_paying_from_the_wallet_needs_the_money_and_membership(client, db, lab, make_user):
    g, (a, b, _c) = lab
    plan = splits.create_plan(db, g.id, a.id, "single", 700, payer_user_id=b.id)
    splits.open_period(db, plan, THIS)
    db.commit()
    cid = splits.contributions(db, g.id)[0].id
    assert call(client, "POST", f"/contributions/{cid}/pay-from-wallet", b).status_code == 400
    outsider = make_user("Out")
    for path in ("pay-from-wallet", "checkout", "waive", "cover-from-pool"):
        r = call(client, "POST", f"/contributions/{cid}/{path}", outsider, json={})
        missing = call(client, "POST", f"/contributions/nope/{path}", outsider, json={})
        assert (r.status_code, r.json()) == (missing.status_code, missing.json()) == (404, {"detail": "contribution not found"})
    for method in ("PATCH", "DELETE"):
        assert call(client, method, f"/plans/{plan.id}", outsider, json={"name": "x"}).status_code == 404
        assert call(client, method, f"/plans/{plan.id}", b, json={"name": "x"}).status_code == 403
    assert _shares(db, g) == {b.id: (700, "open")}


def test_waive(client, db, lab):
    g, (a, b, _c) = lab
    splits.open_period(db, splits.create_plan(db, g.id, a.id, "single", 700, payer_user_id=b.id), THIS)
    db.commit()
    cid = splits.contributions(db, g.id)[0].id
    assert call(client, "POST", f"/contributions/{cid}/waive", b).status_code == 403
    assert call(client, "POST", f"/contributions/{cid}/waive", a).json()["status"] == "waived"
    assert call(client, "POST", f"/contributions/{cid}/checkout", b, json={}).status_code == 400
    assert _notes(db, "payments.share_waived") == [b.id]


def test_pressing_pay_twice_opens_one_payment(client, db, lab):
    g, (a, b, c) = lab
    splits.open_period(db, splits.create_plan(db, g.id, a.id, "single", 700, payer_user_id=b.id), THIS)
    db.commit()
    cid = splits.contributions(db, g.id)[0].id
    one, two = (call(client, "POST", f"/contributions/{cid}/checkout", b, json={}).json() for _ in range(2))
    assert one["checkout_id"] == two["checkout_id"]
    other = call(client, "POST", f"/contributions/{cid}/checkout", c, json={}).json()
    assert other["checkout_id"] != one["checkout_id"]  # a sponsor has their own payment page
    event(client, one, "paid", "p1")
    event(client, other, "paid", "p2")
    db.expire_all()
    share = splits.get_contribution(db, cid)
    assert share.paid_by == b.id and share.paid_via == f"checkout:{one['checkout_id']}"
    assert balance(db, share.wallet_id) == 1400  # the second payment is not lost: it is in the group's wallet
    event(client, other, "refunded", "r2", 700)  # and refunding it does not reopen the share
    db.expire_all()
    assert splits.get_contribution(db, cid).status == "paid"


def test_reminders_are_spaced_and_skip_archived_groups(db, lab):
    g, (a, _b, _c) = lab
    splits.create_plan(db, g.id, a.id, "equal", 900)
    now = utcnow().replace(day=1)
    assert service.run_daily(db, now)["reminders_sent"] == 3
    assert service.run_daily(db, now + timedelta(days=1))["reminders_sent"] == 0  # not every day
    assert service.run_daily(db, now + timedelta(days=5))["reminders_sent"] == 3
    assert service.run_daily(db, now + timedelta(days=10))["reminders_sent"] == 3
    assert service.run_daily(db, now + timedelta(days=15))["reminders_sent"] == 0  # three in all
    from agora.modules.groups import service as gs

    gs.archive(db, g)
    db.commit()
    assert {s for _a, s in _shares(db, g).values()} == {"cancelled"}
    assert db.query(SplitPlan).one().active is False
    nxt = (now + timedelta(days=32)).replace(day=1)
    assert service.run_daily(db, nxt)["contributions_opened"] == 0


def test_account_deletion_cancels_asks_and_keeps_the_books(client, db, lab):
    g, (a, b, _c) = lab
    splits.open_period(db, splits.create_plan(db, g.id, a.id, "equal", 900), THIS)
    w = wallet(db, "user", b.id)
    c = call(client, "POST", f"/wallets/{w}/checkout", b, json={"amount_minor": 800}).json()
    event(client, c, "paid", "p")
    account.delete_account(db, b.id)
    db.commit()
    assert _shares(db, g)[b.id][1] == "cancelled"
    exp = api.export_user_data(db, b.id)
    assert exp["wallets"][0]["balance_minor"] == 800 and "url" not in exp["checkouts"][0]
    from agora.modules.payments.models import Checkout

    db.expire_all()
    assert db.get(Checkout, c["checkout_id"]).url == ""
    assert assert_sound(db)["notes"]["deleted_account_with_money"][0]["wallet_id"] == w  # staff see money left behind


def test_export_is_complete(db, make_user):
    u = make_user()
    w = wallet(db, "user", u.id)
    for i in range(230):
        api.credit_wallet(db, w, 1, "x", f"k{i}")
    assert len(api.export_user_data(db, u.id)["wallets"][0]["ledger"]) == 230


def test_limits_and_currencies(client, db, lab):
    g, (a, b, _c) = lab
    path = f"/groups/{g.id}/plans"

    def make(**kw):
        return call(client, "POST", path, a, json={"mode": "equal", "monthly_amount_minor": 900, **kw}).status_code

    assert make(currency="XYZ") == 400
    assert make(monthly_amount_minor=10**15) == 422
    assert make(mode="single", payer_user_id=b.id, monthly_amount_minor=1_000_001) == 400  # nobody could ever pay it
    assert make(monthly_amount_minor=900.5) == 422 and make(monthly_amount_minor=0) == 422
    assert make(mode="custom", shares_bps={a.id: 10_001, b.id: -1}) == 400
    assert make(currency="cad") == 201
    wallets = call(client, "GET", f"/groups/{g.id}/wallets", b).json()
    assert [w["currency"] for w in wallets["wallets"]] == ["USD", "CAD"]  # money in CAD is not hidden
    assert wallets["can_manage"] is False
    for period in ("2026-13", "9999-01", "2026-1", "abc"):
        assert call(client, "POST", f"/groups/{g.id}/contributions/open?period={period}", a).status_code == 400


def test_preview_matches_what_is_created(client, db, lab):
    g, (a, b, c) = lab
    body = {"mode": "custom", "monthly_amount_minor": 1001, "shares_bps": {a.id: 3333, b.id: 3333, c.id: 3334}}
    pre = call(client, "POST", f"/groups/{g.id}/plans/preview", b, json=body).json()
    assert db.query(SplitPlan).count() == 0
    made = call(client, "POST", f"/groups/{g.id}/plans", a, json=body).json()
    assert pre["amounts"] == made["amounts"] and sum(pre["amounts"].values()) == 1001 == pre["total_minor"]
    tiny = call(client, "POST", f"/groups/{g.id}/plans/preview", a, json={"mode": "equal", "monthly_amount_minor": 100}).json()
    assert len(tiny["below_minimum"]) == 3
    assert call(client, "POST", f"/groups/{g.id}/plans/preview", a, json={**body, "shares_bps": {a.id: 1}}).status_code == 400


def test_next_charge_date(db, lab):
    g, (a, _b, _c) = lab
    p = splits.create_plan(db, g.id, a.id, "equal", 900)
    assert plans.next_charge(db, p, date(2026, 12, 25)) == "2026-12-25"  # not opened yet: with the next daily run
    splits.open_period(db, p, "2026-12")
    assert plans.next_charge(db, p, date(2026, 12, 25)) == "2027-01-01"
    p.active = False
    assert plans.next_charge(db, p) is None


def test_voted_change_is_checked_like_a_request(db, lab, make_user):
    """Any member can put the action to a vote with their own payload."""
    g, (_a, b, _c) = lab
    other_g, _ = group_of(db, make_user, 1)
    foreign = splits.create_plan(db, other_g.id, _[0].id, "equal", 900)

    def vote(payload):
        return apply_plan_proposal(db, {"group_id": g.id, "proposer_id": b.id, "payload": payload})

    assert "error" in vote({"action": "create", "plan": {"mode": "equal", "monthly_amount_minor": "900"}})
    assert "error" in vote({"action": "create", "plan": {"mode": "single", "monthly_amount_minor": 900, "payer_user_id": "x"}})
    assert "error" in vote({"action": "create"}) and "error" in vote({}) and "error" in vote({"action": "update"})
    assert vote({"action": "cancel", "plan_id": foreign.id}) == {"error": "plan belongs to another group"}
    ok = vote({"action": "create", "plan": {"mode": "equal", "monthly_amount_minor": 900, "created_by": "x"}})
    plan = db.get(SplitPlan, ok["plan_id"])
    assert plan.created_by == b.id
    vote({"action": "update", "plan_id": plan.id, "changes": {"active": False, "mode": None}})
    assert plan.active is False
    vote({"action": "cancel", "plan_id": plan.id})
    assert plan.cancelled_at is not None


def test_vote_titles_say_what_changes(client, db, lab, monkeypatch):
    pytest.importorskip("agora.modules.governance.api")
    from agora.modules.governance.models import GovProposal

    monkeypatch.setattr(pr, "charter_requires_vote", lambda db, gid: True)
    g, (a, _b, _c) = lab
    r = call(client, "POST", f"/groups/{g.id}/plans", a, json={"mode": "equal", "monthly_amount_minor": 3000, "currency": "EUR"})
    assert r.status_code == 202
    bad = call(client, "POST", f"/groups/{g.id}/plans", a, json={"mode": "custom", "monthly_amount_minor": 3000})
    assert bad.status_code == 400  # no vote on something that cannot be applied
    plan = splits.create_plan(db, g.id, a.id, "equal", 900)
    db.commit()
    assert call(client, "PATCH", f"/plans/{plan.id}", a, json={"active": False}).status_code == 202
    assert call(client, "DELETE", f"/plans/{plan.id}", a).status_code == 202
    titles = {p.title for p in db.query(GovProposal)}
    assert titles == {'New split plan "Monthly contribution": 30.00 EUR a month, split equally', 'Pause the split plan "Monthly contribution"',
                      'Cancel the split plan "Monthly contribution"'}
    db.expire_all()
    assert db.get(SplitPlan, plan.id).active


def test_no_other_event_breaks_when_payments_has_nothing(db, lab):
    g, _users = lab
    events.publish(db, "group.archived", {"group_id": g.id})
    events.publish(db, "group.member_left", {"group_id": g.id, "user_id": "nobody"})
