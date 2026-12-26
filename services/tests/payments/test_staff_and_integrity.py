"""Staff can close what a retry cannot, and the ledger check finds what is wrong. Double entry is tested with seeded
random operations against a simple model of what every balance must be."""
import random

import pytest

from agora.core.errors import BadRequest
from agora.modules.payments import api, integrity, ledger, reconcile
from agora.modules.payments import checkout as co
from agora.modules.payments.models import Checkout, LedgerEntry, LedgerTransaction, WebhookInbox
from agora.modules.staffaudit.models import StaffAccess
from tests.payments.helpers import assert_sound, balance, call, event, paid_topup, wallet


@pytest.fixture
def staff(make_user, db):
    s = make_user("Staff", is_admin=True)
    db.commit()
    return s


def _held(client, db, make_user, amount=400):
    u = make_user()
    w = wallet(db, "user", u.id)
    c = co.create_checkout(db, w, u.id, 1000, "card")
    db.commit()
    assert event(client, c, "paid", "under", amount).json()["status"] == "held_for_review"
    row = db.query(WebhookInbox).filter(WebhookInbox.event_id == "under").one()
    return u, w, c, row.id


def test_underpaid_topup_can_be_credited_as_reported(client, db, make_user, staff):
    u, w, c, rid = _held(client, db, make_user)
    assert call(client, "GET", f"/checkouts/{c['checkout_id']}", u).json()["state"] == "under_review"
    path = f"/admin/webhooks/{rid}/resolve"
    body = {"action": "credit_reported", "note": "agreed with the payer"}
    assert call(client, "POST", path, u, json=body).status_code == 403
    assert call(client, "POST", path, staff, json={"action": "credit_reported"}).status_code == 422  # a reason is needed
    assert call(client, "POST", path, staff, json=body).json()["status"] == "processed"
    assert call(client, "POST", path, staff, json=body).status_code == 409
    assert balance(db, w) == 400
    assert event(client, c, "refunded", "r", 401).json()["status"] == "held_for_review"  # capped by what was really paid
    assert event(client, c, "refunded", "r2", 400).json()["status"] == "refunded"
    assert balance(db, w) == 0
    assert db.query(StaffAccess).filter(StaffAccess.action == "payments.webhook_credit_reported").count() == 1
    assert_sound(db)


def test_dismissed_event_never_credits(client, db, make_user, staff):
    _u, w, c, rid = _held(client, db, make_user)
    r = call(client, "POST", f"/admin/webhooks/{rid}/resolve", staff, json={"action": "dismiss", "note": "refunded there"})
    assert r.json()["status"] == "ignored"
    assert event(client, c, "paid", "under", 400).json()["status"] == "ignored" and balance(db, w) == 0
    call(client, "POST", f"/admin/webhooks/{rid}/retry", staff)
    assert balance(db, w) == 0


def test_only_an_amount_difference_can_be_credited(client, db, make_user, staff):
    u = make_user()
    w = wallet(db, "user", u.id)
    c = co.create_checkout(db, w, u.id, 1000, "card")
    db.commit()
    event(client, {**c, "currency": "EUR"}, "paid", "eur")
    rid = db.query(WebhookInbox).one().id
    r = call(client, "POST", f"/admin/webhooks/{rid}/resolve", staff, json={"action": "credit_reported", "note": "please"})
    assert r.status_code == 400 and balance(db, w) == 0


def test_stale_checkout_ends_and_a_last_answer_still_counts(db, make_user):
    from datetime import timedelta

    from agora.core.ids import utcnow
    from agora.modules.payments.providers import get_provider

    u = make_user()
    w = wallet(db, "user", u.id)
    ids = []
    for state in ("open", "paid"):
        c = db.get(Checkout, co.create_checkout(db, w, u.id, 700, "card")["checkout_id"])
        c.created_at = utcnow() - timedelta(days=9)
        get_provider("fake").set_state(c.provider_ref, state)
        ids.append(c.id)
    db.commit()
    assert reconcile.reconcile_pending(db)["closed_stale"] == 1
    db.commit()
    db.expire_all()
    assert [db.get(Checkout, i).status for i in ids] == ["expired", "paid"] and balance(db, w) == 700
    assert "closed_stale" not in reconcile.reconcile_pending(db)


def test_ledger_check_finds_each_kind_of_damage(client, db, make_user, staff):
    u = make_user()
    w = wallet(db, "user", u.id)
    c = paid_topup(client, db, w, u)
    assert call(client, "GET", "/admin/ledger-check", staff).json()["ok"] is True
    assert call(client, "GET", "/admin/ledger-check", u).status_code == 403
    e = db.query(LedgerEntry).filter(LedgerEntry.wallet_id == w).one()
    e.amount_minor = 1001
    db.commit()
    out = integrity.check(db)
    assert not out["ok"] and len(out["problems"]["unbalanced_transactions"]) == 1 and out["currency_totals"] == {"USD": 1}
    e.amount_minor, e.currency = 1000, "EUR"
    db.commit()
    assert integrity.check(db)["problems"]["stray_entries"] == [e.id]
    e.currency = "USD"
    db.get(Checkout, c["checkout_id"]).refunded_minor = 5
    db.commit()
    assert integrity.check(db)["problems"]["checkouts_off"] == [c["checkout_id"]]
    assert integrity.run(db)["ok"] is False


@pytest.mark.parametrize("seed", range(6))
def test_random_operations_keep_the_books_balanced(db, make_user, seed):
    rnd = random.Random(seed)
    users = [make_user() for _ in range(4)]
    ws = [wallet(db, "user", u.id) for u in users] + [wallet(db, "user", users[0].id, "EUR")]
    model = dict.fromkeys(ws, 0)
    done: list[tuple] = []
    for i in range(150):
        op, w, amt = rnd.choice(("credit", "charge", "transfer", "refund", "bad", "replay")), rnd.choice(ws), rnd.randint(1, 900)
        if op == "replay" and done:
            fn, args = rnd.choice(done)
            fn(db, *args)  # the identical request again changes nothing
        elif op == "credit":
            args = (w, amt, "m", f"k{i}")
            api.credit_wallet(db, *args)
            model[w] += amt
            done.append((api.credit_wallet, args))
        elif op == "charge":
            args = (w, amt, "m", f"k{i}")
            ok = api.charge_wallet(db, *args)
            assert ok is (model[w] >= amt)
            if ok:
                model[w] -= amt
                done.append((api.charge_wallet, args))
        elif op == "transfer":
            to = rnd.choice(ws)
            args = (w, to, amt, "m", f"k{i}")
            if w == to or (w == ws[-1]) != (to == ws[-1]):  # same wallet, or another currency
                with pytest.raises(BadRequest):
                    api.transfer_between_wallets(db, *args)
                continue
            ok = api.transfer_between_wallets(db, *args)
            assert ok is (model[w] >= amt)
            if ok:
                model[w] -= amt
                model[to] += amt
                done.append((api.transfer_between_wallets, args))
        elif op == "refund":
            ledger.refund_debit(db, w, amt, "m", f"k{i}", "fake")
            model[w] -= amt
        elif op == "bad":
            for wrong in (0, -amt, 1.5, True, "5", 10**15):
                with pytest.raises(BadRequest):
                    api.credit_wallet(db, w, wrong, "m", f"bad{i}")
        db.flush()
    assert {w: ledger.balance(db, w) for w in ws} == model
    assert db.query(LedgerTransaction).count() * 2 == db.query(LedgerEntry).count()
    assert_sound(db)


def test_a_failed_daily_check_tells_the_admins_without_figures(client, db, make_user, monkeypatch):
    told = []
    monkeypatch.setattr(integrity, "notify", lambda _db, uid, kind, title, body, data: told.append((uid, title + body)))
    make_user("Member")
    boss = make_user("Boss", is_admin=True)
    integrity.run(db)
    assert told == []
    w = ledger.get_or_create(db, "user", boss.id, "USD")
    db.add(LedgerEntry(transaction_id="gone", account=f"wallet:{w.id}", wallet_id=w.id, amount_minor=777, currency="USD"))
    integrity.run(db)
    assert [uid for uid, _ in told] == [boss.id] and "777" not in told[0][1]
