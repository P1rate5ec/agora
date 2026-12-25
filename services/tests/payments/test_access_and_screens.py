"""Who sees which wallet, and what the money screens are told: mode, statement, CSV, top-ups, one checkout."""
import csv
import io

import httpx
import pytest
from fastapi import HTTPException

from agora.core import groups
from agora.core.config import get_settings
from agora.core.models import User
from agora.modules.payments import api, ledger, providers, statement
from agora.modules.payments import checkout as co
from agora.modules.payments.models import Checkout
from agora.modules.payments.providers import get_provider
from agora.modules.staffaudit.models import StaffAccess
from tests.payments.helpers import assert_sound, balance, call, event, group_of, paid_topup, wallet

READS = ("ledger", "statement", "statement.csv", "topups")


@pytest.fixture
def people(db, make_user):
    bot = User(display_name="Bot", is_agent=True, adult_confirmed=True, is_admin=True)
    db.add(bot)
    db.commit()
    return make_user("Out"), make_user("Admin", is_admin=True), bot


def test_wallet_permissions_matrix(client, db, make_user, people):
    out, admin, _bot = people
    g, (a, b, _c) = group_of(db, make_user)
    group_w, own = wallet(db, "group", g.id), wallet(db, "user", b.id)
    for path in READS:
        assert call(client, "GET", f"/wallets/{group_w}/{path}", b).status_code == 200
        assert call(client, "GET", f"/wallets/{own}/{path}", b).status_code == 200
        for w, who in ((group_w, out), (group_w, admin), (own, a), (own, admin), (own, out)):
            r, missing = (call(client, "GET", f"/wallets/{x}/{path}", who) for x in (w, "nope"))
            assert (r.status_code, r.text) == (missing.status_code, missing.text) and r.status_code == 403
    groups.remove_member(db, g.id, b.id)
    db.commit()
    assert call(client, "GET", f"/wallets/{group_w}/statement", b).status_code == 403
    low = {"threshold_minor": 100}
    assert call(client, "PUT", f"/wallets/{group_w}/low-balance", a, json=low).json()["low_threshold_minor"] == 100
    assert call(client, "PUT", f"/wallets/{group_w}/low-balance", _c, json=low).status_code == 403
    assert call(client, "PUT", f"/wallets/{own}/low-balance", a, json=low).status_code == 403
    assert call(client, "PUT", f"/wallets/{own}/low-balance", b, json={"threshold_minor": -1}).status_code == 422


def test_pool_wallets_are_private(client, db, people, monkeypatch):
    """A deal's wallet: only the people on that deal. Fees and donations: human admins, and the look is recorded."""
    import agora.modules.escrow.api as escrow

    out, admin, bot = people

    def deal_card(db, deal_id, viewer_id):
        if (deal_id, viewer_id) != ("d1", out.id):
            raise HTTPException(status_code=404, detail="deal not found")
        return {}

    monkeypatch.setattr(escrow, "deal_card", deal_card)
    deal, other, fees, donations = (wallet(db, "pool", o) for o in
                                    ("escrow_deal:d1", "escrow_deal:d2", "escrow_fees", ledger.POOL_OWNER_ID))
    assert call(client, "GET", f"/wallets/{deal}/statement", out).status_code == 200
    for w in (other, fees, donations):
        assert call(client, "GET", f"/wallets/{w}/statement", out).status_code == 403
        assert call(client, "GET", f"/wallets/{w}/ledger", bot).status_code == 403  # an AI agent is never staff here
    assert db.query(StaffAccess).filter(StaffAccess.action == "payments.pool_view").count() == 0
    assert call(client, "GET", f"/wallets/{other}/statement", admin).status_code == 200
    assert db.query(StaffAccess).filter(StaffAccess.action == "payments.pool_view").count() == 1
    assert call(client, "PUT", f"/wallets/{fees}/low-balance", admin, json={"threshold_minor": 1}).status_code == 403


def test_real_deal_wallet_through_escrow(client, db, make_user, people):
    """With the escrow module's own rules: an outsider never sees the wallet, whatever deal id is in it."""
    out, *_ = people
    w = wallet(db, "pool", "escrow_deal:does-not-exist")
    assert call(client, "GET", f"/wallets/{w}/ledger", out).status_code == 403


def test_statement_running_balance_filters_pages_and_csv(client, db, make_user):
    u = make_user()
    w = wallet(db, "user", u.id)
    for i in range(5):
        api.credit_wallet(db, w, 100 + i, f"in {i}", f"c{i}")
        api.charge_wallet(db, w, 10, '=HYPERLINK("x")', f"o{i}")
    db.commit()
    base = f"/wallets/{w}/statement"
    full = call(client, "GET", base, u).json()
    assert full["count"] == 10 and full["next_cursor"] is None and (full["in_minor"], full["out_minor"]) == (510, 50)
    assert full["entries"][0]["balance_after_minor"] == balance(db, w) == 460
    run = 0
    for e in reversed(full["entries"]):
        run += e["amount_minor"]
        assert e["balance_after_minor"] == run
    seen, cursor = [], None
    while True:
        q = f"?limit=3{f'&cursor={cursor}' if cursor else ''}"
        page = call(client, "GET", base + q, u).json()
        seen += page["entries"]
        if (cursor := page["next_cursor"]) is None:
            break
    assert seen == full["entries"]
    only_out = call(client, "GET", base + "?direction=out&kind=charge", u).json()
    assert only_out["count"] == 5 and only_out["entries"] == [e for e in full["entries"] if e["amount_minor"] < 0]
    assert call(client, "GET", base + "?until=2020-01-01", u).json()["count"] == 0
    for bad in ("?since=2027-01-02&until=2027-01-01", "?cursor=nope"):
        assert call(client, "GET", base + bad, u).status_code == 400
    assert call(client, "GET", base + "?kind=evil", u).status_code == 422
    r = call(client, "GET", base + ".csv", u)
    assert r.headers["content-type"].startswith("text/csv") and "attachment" in r.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert len(rows) == 10 and rows[0]["amount"] == "1.00" and rows[-1]["balance_after"] == "4.60"
    assert rows[1]["amount"] == "-0.10" and rows[1]["note"].startswith("'=")  # never run as a formula


def test_cursor_of_another_wallet_is_refused(client, db, make_user):
    a, b = make_user(), make_user()
    wa, wb = wallet(db, "user", a.id), wallet(db, "user", b.id)
    api.credit_wallet(db, wb, 100, "x", "k")
    db.commit()
    eid = ledger.history(db, wb)[0]["entry_id"]
    assert call(client, "GET", f"/wallets/{wa}/statement?cursor={eid}", a).status_code == 400


def test_config_follows_the_server(client, db, make_user, monkeypatch):
    u = make_user()
    cfg = call(client, "GET", "/config", u).json()
    assert cfg["mode"] == "simulated" and "no real money" in cfg["mode_text"] and cfg["paused"] is False
    s = providers.payments_settings()

    def mode(**kw):
        monkeypatch.setattr(providers, "payments_settings", lambda: s.model_copy(update=kw))
        monkeypatch.setattr(providers, "_overrides", {})
        return providers.method_mode("card" if "card_provider" in kw else "crypto")

    assert mode(card_provider="stripe") == "unavailable"
    assert mode(card_provider="stripe", stripe_secret_key="sk_test_1") == "test"
    assert mode(card_provider="stripe", stripe_secret_key="sk_live_1") == "live"
    assert mode(card_provider="stripe", stripe_secret_key="odd") == "live"  # never "practice" when unsure
    btc = {"crypto_provider": "btcpay", "btcpay_url": "u", "btcpay_api_key": "k", "btcpay_store_id": "s"}
    assert mode(**btc) == "live" and mode(**btc, btcpay_test_mode=True) == "test"
    get_settings().env = "production"
    assert mode(card_provider="fake") == "unavailable"


def test_kill_switch_is_visible_and_stops_only_outgoing(client, db, make_user, monkeypatch):
    from agora.modules.payments import killswitch
    from agora.modules.payments import router as rt

    u = make_user()
    w = wallet(db, "user", u.id)
    c = co.create_checkout(db, w, u.id, 1000, "card")
    db.commit()
    monkeypatch.setattr(killswitch, "payments_paused", lambda db: True)
    monkeypatch.setattr(rt, "payments_paused", lambda db: True)
    assert call(client, "GET", "/config", u).json()["paused"] is True
    assert call(client, "POST", f"/wallets/{w}/checkout", u, json={"amount_minor": 100}).status_code == 503
    assert event(client, c, "paid", "p").status_code == 200 and balance(db, w) == 1000  # money that arrived is recorded
    assert event(client, c, "dispute_debit", "d", 1000, detail="dp:x").status_code == 200 and balance(db, w) == 0


def test_topups_hide_who_paid_and_the_payment_page(client, db, make_user):
    g, (a, b, _c) = group_of(db, make_user)
    w = wallet(db, "group", g.id)
    paid_topup(client, db, w, a)
    waiting = call(client, "POST", f"/wallets/{w}/checkout", a, json={"amount_minor": 500}).json()
    mine = call(client, "GET", f"/wallets/{w}/topups", a).json()
    assert [(t["state"], t["mine"], bool(t["url"])) for t in mine] == [("waiting", True, True), ("paid", True, False)]
    theirs = call(client, "GET", f"/wallets/{w}/topups", b).json()
    assert {(t["mine"], t["payer_user_id"], t["url"]) for t in theirs} == {(False, None, None)}
    for method, path in (("GET", ""), ("POST", "/check"), ("POST", "/cancel")):
        r = call(client, method, f"/checkouts/{waiting['checkout_id']}{path}", b)
        assert r.status_code == 404  # another member's payment
    pool = wallet(db, "pool", ledger.POOL_OWNER_ID)
    paid_topup(client, db, pool, a)
    assert len(call(client, "GET", f"/wallets/{pool}/topups", a).json()) == 1
    assert call(client, "GET", f"/wallets/{pool}/topups", b).json() == []


def test_practice_page_pays_or_gives_up(client, db, make_user):
    u, v = make_user(), make_user()
    w = wallet(db, "user", u.id)

    def new():
        return call(client, "POST", f"/wallets/{w}/checkout", u, json={"amount_minor": 1200}).json()

    c = new()
    assert c["simulated"] is True and c["url"].endswith(f"/payments/practice/fake_cs_{c['checkout_id']}")
    path = f"/checkouts/{c['checkout_id']}"
    assert call(client, "POST", f"{path}/simulate", v, json={"outcome": "paid"}).status_code == 404
    r = call(client, "POST", f"{path}/simulate", u, json={"outcome": "paid"}).json()
    assert r["state"] == "paid" and balance(db, w) == 1200
    call(client, "POST", f"{path}/simulate", u, json={"outcome": "paid"})
    assert balance(db, w) == 1200
    c2 = new()
    assert call(client, "POST", f"/checkouts/{c2['checkout_id']}/cancel", u).json()["state"] == "not_completed"
    assert call(client, "POST", f"/checkouts/{c2['checkout_id']}/cancel", u).status_code == 409
    c3 = new()
    get_settings().env = "production"
    r = call(client, "POST", f"/checkouts/{c3['checkout_id']}/simulate", u, json={"outcome": "paid"})
    assert r.status_code in (401, 404) and balance(db, w) == 1200


def test_check_now_asks_the_partner_but_not_all_the_time(client, db, make_user, monkeypatch):
    u = make_user()
    w = wallet(db, "user", u.id)
    c = call(client, "POST", f"/wallets/{w}/checkout", u, json={"amount_minor": 1200}).json()
    fake, asked = get_provider("fake"), []
    ref = f"fake_cs_{c['checkout_id']}"
    real = fake.retrieve_checkout
    monkeypatch.setattr(fake, "retrieve_checkout", lambda r: asked.append(r) or real(r))
    path = f"/checkouts/{c['checkout_id']}/check"
    assert call(client, "POST", path, u).json()["state"] == "waiting"
    fake.set_state(ref, "paid")
    assert call(client, "POST", path, u).json()["state"] == "waiting" and len(asked) == 1
    db.expire_all()
    db.get(Checkout, c["checkout_id"]).reconciled_at = None
    db.commit()
    assert call(client, "POST", path, u).json()["state"] == "paid"
    assert balance(db, w) == 1200


def test_cancel_loses_to_a_payment(client, db, make_user, monkeypatch):
    u = make_user()
    w = wallet(db, "user", u.id)
    c = call(client, "POST", f"/wallets/{w}/checkout", u, json={"amount_minor": 1200}).json()

    def refuse(ref):
        raise httpx.HTTPStatusError("400", request=httpx.Request("POST", "https://x.invalid"), response=httpx.Response(400))

    monkeypatch.setattr(get_provider("fake"), "expire_checkout", refuse)
    assert call(client, "POST", f"/checkouts/{c['checkout_id']}/cancel", u).status_code == 409
    db.expire_all()
    assert db.get(Checkout, c["checkout_id"]).status == "pending"


@pytest.mark.parametrize("exc", [httpx.ConnectError("down"), KeyError("id"), ValueError("odd")])
def test_partner_down_is_a_clear_answer_and_leaves_nothing(client, db, make_user, monkeypatch, exc):
    u = make_user()
    w = wallet(db, "user", u.id)

    def boom(**_kw):
        raise exc

    monkeypatch.setattr(get_provider("fake"), "create_checkout", boom)
    r = call(client, "POST", f"/wallets/{w}/checkout", u, json={"amount_minor": 1200})
    assert r.status_code == 503 and "Nothing was charged" in r.json()["detail"]
    db.expire_all()
    assert db.query(Checkout).count() == 0


def test_amount_limits(client, db, make_user):
    u = make_user()
    w = wallet(db, "user", u.id)
    path = f"/wallets/{w}/checkout"
    for amount, code in ((49, 400), (50, 200), (1_000_000, 200), (1_000_001, 400), (10**30, 422), (True, 422), ("50", 422)):
        assert call(client, "POST", path, u, json={"amount_minor": amount}).status_code == code, amount
    # another module asking for a tiny shortfall still gets a payable page; the rest stays in the wallet
    assert api.create_checkout(db, w, u.id, 7)["amount_minor"] == 50
    btc = wallet(db, "user", u.id, "BTC")
    assert call(client, "POST", f"/wallets/{btc}/checkout", u, json={"amount_minor": 5000}).status_code == 400  # card
    assert call(client, "POST", f"/wallets/{btc}/checkout", u, json={"amount_minor": 5000, "method": "crypto"}).status_code == 200


def test_open_payment_pages_are_limited(client, db, make_user):
    u = make_user()
    w = wallet(db, "user", u.id)
    codes = [call(client, "POST", f"/wallets/{w}/checkout", u, json={"amount_minor": 100}).status_code for _ in range(22)]
    assert codes == [200] * co.MAX_OPEN_PER_HOUR + [429] * 2


def test_archived_group_takes_no_money(client, db, make_user):
    g, (a, *_r) = group_of(db, make_user)
    w = wallet(db, "group", g.id)
    g.status = "archived"
    db.commit()
    assert call(client, "POST", f"/wallets/{w}/checkout", a, json={"amount_minor": 100}).status_code == 409
    assert call(client, "GET", f"/groups/{g.id}/wallets", a).json()["archived"] is True


def test_transfer_updates_the_low_balance_state_of_both_wallets(db, make_user):
    a, b = make_user(), make_user()
    wa, wb = wallet(db, "user", a.id), wallet(db, "user", b.id)
    api.credit_wallet(db, wa, 1000, "x", "k")
    api.set_low_balance(db, wa, 500)
    api.set_low_balance(db, wb, 500)
    assert ledger.get_wallet(db, wb).low_since is not None
    assert api.transfer_between_wallets(db, wa, wb, 600, "t", "t1")
    assert ledger.get_wallet(db, wa).low_since is not None and ledger.get_wallet(db, wb).low_since is None
    assert_sound(db)


def test_state_words():
    c = Checkout(amount_minor=100, refunded_minor=0, disputed_minor=0, status="paid")
    assert statement.topup_state(c, False) == "paid" and statement.topup_state(c, True) == "under_review"
    c.refunded_minor = 40
    assert statement.topup_state(c, False) == "partly_refunded"


def test_every_payments_route_is_listed_flat_and_paying_needs_an_adult():
    """A nested router would hide its routes from the age-gate and module-switch checks that walk the list."""
    from fastapi.routing import APIRoute

    from agora.core.auth import require_adult_human
    from agora.modules.payments.router import router

    assert all(isinstance(r, APIRoute) for r in router.routes)
    gated = {r.path for r in router.routes if any(d.call is require_adult_human for d in r.dependant.dependencies)}
    for tail in ("wallets/{wallet_id}/checkout", "contributions/{contribution_id}/checkout",
                 "contributions/{contribution_id}/pay-from-wallet", "contributions/{contribution_id}/waive",
                 "contributions/{contribution_id}/cover-from-pool", "plans/{plan_id}", "wallets/{wallet_id}/low-balance"):
        assert f"/payments/{tail}" in gated, tail
