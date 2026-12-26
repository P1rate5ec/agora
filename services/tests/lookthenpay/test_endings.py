"""Every ending removes the held file and the unused key, and never keeps anybody's money."""
from datetime import timedelta

import pytest

from agora.core import events, sideeffects
from agora.core.ids import utcnow
from agora.modules.escrow import providers
from agora.modules.lookthenpay import api, checker, held, service
from agora.modules.seal import api as seal
from tests.conftest import auth
from tests.lookthenpay.helpers import KEY_B64, L, ask, bought, deal_of, hand_over, new_listing, ok, pay, see


def _refunded_total():
    return sum(c[1]["amount_minor"] for c in providers.get_card_provider().calls if c[0] == "refund")


def _nothing_left(db, pid, tmp_path):
    p = service.get_purchase(db, pid)
    db.refresh(p)
    assert not [f for f in (tmp_path / "held").rglob("*") if f.is_file()]
    assert p.wiped_at is not None
    if p.key_seal_id:
        assert seal.owner_payload(db, p.key_seal_id, service.key_owner(p)) is None


@pytest.mark.parametrize("step", ["asked", "key", "half", "deposited", "funded"])
@pytest.mark.parametrize("who", ["seller", "buyer"])
def test_walk_away_at_every_step(client, db, make_user, tmp_path, step, who):
    seller, buyer = make_user(), make_user()
    pid = ask(client, new_listing(client, seller)["id"], buyer)["id"]
    if step in ("key", "half"):
        ok(client.post(f"{L}/purchases/{pid}/deposit", json={"key_b64": KEY_B64}, headers=auth(seller)))
    if step == "half":
        ok(client.post(f"{L}/purchases/{pid}/file?offset=0", content=b"abc", headers=auth(seller)))
    if step in ("deposited", "funded"):
        ok(hand_over(client, pid, seller)[0])
    if step == "funded":
        pay(client, db, pid, buyer)
    v = ok(client.post(f"{L}/purchases/{pid}/abandon", headers=auth({"seller": seller, "buyer": buyer}[who])))
    assert v["state"] == ("refunded" if step == "funded" else "cancelled") and v["next"] == "done"
    assert client.post(f"{L}/purchases/{pid}/abandon", headers=auth(buyer)).status_code == 409
    assert _refunded_total() == (25_000 if step == "funded" else 0)
    _nothing_left(db, pid, tmp_path)


@pytest.mark.parametrize("step", ["asked", "deposited", "funded"])
def test_time_runs_out(client, db, make_user, tmp_path, step):
    seller, buyer = make_user(), make_user()
    pid = ask(client, new_listing(client, seller)["id"], buyer)["id"]
    if step != "asked":
        ok(hand_over(client, pid, seller)[0])
    if step == "funded":
        pay(client, db, pid, buyer)
    db.expire_all()
    api.sweep(db, utcnow() + timedelta(days=13))
    assert service.get_purchase(db, pid).state in service.OPEN
    api.sweep(db, utcnow() + timedelta(days=15))
    sideeffects.drain(db)
    db.commit()
    assert see(client, pid, buyer)["state"] == ("refunded" if step == "funded" else "expired")
    assert _refunded_total() == (25_000 if step == "funded" else 0)
    _nothing_left(db, pid, tmp_path)


def test_checkout_that_finishes_after_the_end_is_refunded(client, db, make_user, tmp_path):
    """Walking away cancels the deal; a card page that was paid a moment earlier is refunded in full, once."""
    from tests.escrow.flow import hook

    seller, buyer = make_user(), make_user()
    pid = ask(client, new_listing(client, seller)["id"], buyer)["id"]
    ok(hand_over(client, pid, seller)[0])
    page = ok(client.post(f"{L}/purchases/{pid}/fund", headers=auth(buyer)))["checkout_url"]
    assert page and ok(client.post(f"{L}/purchases/{pid}/fund", headers=auth(buyer)))["checkout_url"] == page
    paid_on = next(c[1]["ref"] for c in providers.get_card_provider().calls if c[0] == "create_hold")
    ok(client.post(f"{L}/purchases/{pid}/abandon", headers=auth(buyer)))
    db.expire_all()
    assert deal_of(db, pid)["state"] == "cancelled"
    for _ in range(2):
        hook(db, "funded", paid_on, event_id="late")
        sideeffects.drain(db)
    db.commit()
    assert _refunded_total() == 25_000 and see(client, pid, buyer)["state"] == "cancelled"


def test_paying_from_the_phone_app_is_refused(client, db, make_user):
    seller, buyer = make_user(), make_user()
    pid = ask(client, new_listing(client, seller)["id"], buyer)["id"]
    ok(hand_over(client, pid, seller)[0])
    r = client.post(f"{L}/purchases/{pid}/fund", headers={**auth(buyer), "X-Agora-Client": "ios"})
    assert r.status_code == 403
    r = client.post(f"{L}/purchases/{pid}/fund", headers={**auth(buyer), "User-Agent": "ZulipFlutter/1.0 (iOS 18)"})
    assert r.status_code == 403


def test_decision_on_the_deal_card_reaches_the_purchase(client, db, make_user, tmp_path):
    from agora.modules.escrow import api as escrow

    seller, buyer = make_user(), make_user()
    pid = bought(client, db, seller, buyer)
    p = service.get_purchase(db, pid)
    escrow.refund_milestone(db, p.deal_id, p.milestone_id, "mutual")
    sideeffects.drain(db)
    db.commit()
    assert see(client, pid, buyer)["state"] == "refunded"
    _nothing_left(db, pid, tmp_path)


def test_download_window_reminder_then_removal(client, db, make_user, tmp_path):
    seller, buyer = make_user(), make_user()
    pid = bought(client, db, seller, buyer)
    ok(client.post(f"{L}/purchases/{pid}/check", headers=auth(buyer)))
    db.expire_all()
    api.sweep(db, utcnow() + timedelta(days=26))
    api.sweep(db, utcnow() + timedelta(days=27))
    steps = [h["step"] for h in service.get_purchase(db, pid).history]
    assert steps.count("reminded") == 1 and held.package_path(service.get_purchase(db, pid).ground_session_id)
    api.sweep(db, utcnow() + timedelta(days=31))
    db.commit()
    v = see(client, pid, buyer)
    assert v["state"] == "exchanged" and v["next"] == "done" and not v["package"]["available"]
    assert client.get(f"{L}/purchases/{pid}/file", headers=auth(buyer)).status_code == 409
    _nothing_left(db, pid, tmp_path)


def test_failed_wipe_is_retried(client, db, make_user, tmp_path):
    seller, buyer = make_user(), make_user()
    pid = bought(client, db, seller, buyer)
    checker.get_ground().fail_wipe = True
    v = ok(client.post(f"{L}/purchases/{pid}/abandon", headers=auth(buyer)))
    assert v["state"] == "refunded" and v["error"] == "wipe pending"
    checker.get_ground().fail_wipe = False
    db.expire_all()
    api.sweep(db)
    _nothing_left(db, pid, tmp_path)


def test_orphan_folders_are_swept(db, tmp_path):
    import os

    old, young = held.open_dir(), held.open_dir()
    stranger = held.base() / "keep-me"
    stranger.mkdir()
    for d in (held.base() / old, stranger):
        os.utime(d, (1, 1))
    assert api.sweep(db)["folders"] == 1
    assert not (held.base() / old).exists() and (held.base() / young).exists() and stranger.exists()


@pytest.mark.parametrize("who", ["seller", "buyer"])
@pytest.mark.parametrize("step", ["asked", "funded", "exchanged"])
def test_account_deletion(client, db, make_user, tmp_path, who, step):
    seller, buyer = make_user(), make_user()
    lid = new_listing(client, seller)["id"]
    pid = ask(client, lid, buyer)["id"]
    if step != "asked":
        ok(hand_over(client, pid, seller)[0])
        pay(client, db, pid, buyer)
    if step == "exchanged":
        ok(client.post(f"{L}/purchases/{pid}/check", headers=auth(buyer)))
    db.expire_all()
    gone, other = (seller, buyer) if who == "seller" else (buyer, seller)
    assert api.export_user_data(db, gone.id)["purchases"][0]["id"] == pid
    events.publish(db, "user.deleted", {"user_id": gone.id})
    sideeffects.drain(db)
    db.commit()
    v = see(client, pid, other)
    assert v["state"] == {"asked": "cancelled", "funded": "refunded", "exchanged": "exchanged"}[step]
    assert _refunded_total() == (25_000 if step == "funded" else 0)
    if who == "seller" and step == "exchanged":  # what was paid for stays available
        assert client.get(f"{L}/purchases/{pid}/file", headers=auth(buyer)).status_code == 200
        assert ok(client.get(f"{L}/purchases/{pid}/key", headers=auth(buyer))) == {"key_b64": KEY_B64}
    else:
        _nothing_left(db, pid, tmp_path)
    if who == "seller":
        assert "Clinic" not in str(api.export_user_data(db, seller.id)["listings"])
        assert "diagnosis" not in str(v["descriptor"])


def test_export_has_no_key(client, db, make_user):
    seller, buyer = make_user(), make_user()
    bought(client, db, seller, buyer)
    db.expire_all()
    for u in (seller, buyer):
        out = api.export_user_data(db, u.id)
        assert KEY_B64 not in str(out) and len(out["purchases"]) == 1
    assert len(api.export_user_data(db, seller.id)["listings"]) == 1


def test_seller_cannot_fill_the_disk(client, db, make_user, monkeypatch):
    seller, a, b = make_user(), make_user(), make_user()
    monkeypatch.setattr(held, "max_artifact_bytes", lambda: 20_000)
    monkeypatch.setattr(held, "MAX_PER_SELLER", 0)
    lid = new_listing(client, seller)["id"]
    p1, p2 = ask(client, lid, a)["id"], ask(client, lid, b)["id"]
    ok(hand_over(client, p1, seller)[0])
    ok(client.post(f"{L}/purchases/{p2}/deposit", json={"key_b64": KEY_B64}, headers=auth(seller)))
    assert client.post(f"{L}/purchases/{p2}/file?offset=0", content=b"x", headers=auth(seller)).status_code == 409
    ok(client.post(f"{L}/purchases/{p1}/abandon", headers=auth(a)))
    ok(client.post(f"{L}/purchases/{p2}/file?offset=0", content=b"x", headers=auth(seller)))
    r = client.post(f"{L}/purchases/{p2}/file?offset=1", content=b"x" * 20_100, headers=auth(seller))
    assert r.status_code == 409 and "larger than" in r.json()["detail"]


def test_purge_only_removes_what_is_over(client, db, make_user, tmp_path, monkeypatch):
    """Runs with every feature off: expired unpaid files go, a paid file its buyer has not fetched yet stays."""
    from agora.core import release

    seller, buyer = make_user(), make_user()
    asked = ask(client, new_listing(client, seller)["id"], buyer)["id"]
    ok(client.post(f"{L}/purchases/{asked}/deposit", json={"key_b64": KEY_B64}, headers=auth(seller)))
    paid = bought(client, db, seller, buyer)
    service.run_check(db, paid, None)
    assert service.get_purchase(db, paid).state == "exchanged"
    db.commit()  # the seller is paid here
    calls = len(providers.get_card_provider().calls)

    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "launch")
    assert not release.is_running("lookthenpay") and not release.is_running("seal")
    assert api.purge_held(db) == {"purchases": 0, "folders": 0}
    later = utcnow() + timedelta(days=400)
    assert api.purge_held(db, now=later)["purchases"] == 1
    p, q = service.get_purchase(db, asked), service.get_purchase(db, paid)
    assert p.state == "expired" and p.wiped_at is not None and p.error is None
    assert q.state == "exchanged" and q.wiped_at is None and held.package_path(q.ground_session_id)
    q.history = [*q.history, {"step": "downloaded", "at": later.isoformat()}]
    db.flush()
    assert api.purge_held(db, now=later)["purchases"] == 1
    assert q.wiped_at is not None and not held.package_path(q.ground_session_id)
    assert len(providers.get_card_provider().calls) == calls

    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "all")
    for x in (asked, paid):
        assert seal.owner_payload(db, service.get_purchase(db, x).key_seal_id, service.key_owner(p if x == asked else q)) is None


def test_clean_up_jobs_run_while_the_features_are_off(monkeypatch):
    from types import SimpleNamespace

    from agora.core import release
    from agora.modules.surveys import api as surveys

    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "launch")
    jobs = {name: release.job_allowed(SimpleNamespace(name=name, func=fn, source=name.split(".")[0]))
            for name, fn, _ in [*api.PERIODIC_JOBS, *surveys.PERIODIC_JOBS]}
    assert jobs["lookthenpay.purge_held"] and jobs["surveys.purge_expired"]
    assert not jobs["lookthenpay.sweep"] and not jobs["surveys.close_due"]
