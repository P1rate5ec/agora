"""Listing to download through HTTP, who may do what, and that the buyer gets exactly what was checked."""
import hashlib
from pathlib import Path

import pytest

from agora.core.events import handlers_for, subscribe
from agora.modules.escrow import api as escrow
from agora.modules.escrow import providers
from agora.modules.lookthenpay import checker, held, service
from tests.conftest import auth
from tests.lookthenpay.helpers import (
    CLAIMS,
    CSV,
    KEY,
    KEY_B64,
    LISTING,
    SHA,
    L,
    ask,
    bought,
    deal_of,
    hand_over,
    new_listing,
    ok,
    pay,
    see,
)


@pytest.fixture
def notes():
    seen = []

    def handler(_db, payload):
        if payload["kind"].startswith("lookthenpay."):
            seen.append(payload)

    subscribe("notify")(handler)
    yield seen
    handlers_for("notify")
    from agora.core import events

    events._handlers["notify"].remove(handler)


def test_whole_story(client, db, make_user, tmp_path, notes):
    seller, buyer = make_user("Sana"), make_user("Bo")
    listing = new_listing(client, seller)
    assert listing["mine"] and listing["assertions"][0]["text"] == "Has at least 300 rows"
    found = ok(client.get(f"{L}/listings?q=clinic%20diagnosis", headers=auth(buyer)))["items"]
    assert [x["id"] for x in found] == [listing["id"]] and not found[0]["mine"]
    pid = ask(client, listing["id"], buyer, revision=1)["id"]
    assert ok(client.get(f"{L}/listings/{listing['id']}", headers=auth(buyer)))["my_purchase_id"] == pid
    assert see(client, pid, buyer)["next"] == "wait_for_file" and see(client, pid, seller)["next"] == "hand_over"
    assert see(client, pid, seller)["upload"]["chunk_bytes"] < 1_048_576  # fits this server's request limit
    done, package = hand_over(client, pid, seller)
    assert ok(done)["state"] == "deposited"
    assert see(client, pid, buyer)["next"] == "pay" and see(client, pid, seller)["next"] == "wait_for_payment"
    # only ciphertext is on disk
    files = [f for f in (tmp_path / "held").rglob("*") if f.is_file()]
    assert len(files) == 1 and files[0].read_bytes() == package and b"diagnosis" not in package and CSV[:40] not in package
    pay(client, db, pid, buyer)
    v = see(client, pid, buyer)
    assert v["next"] == "check" and v["money"] == "held"
    for path in ("key", "file"):
        assert client.get(f"{L}/purchases/{pid}/{path}", headers=auth(buyer)).status_code == 404
    v = ok(client.post(f"{L}/purchases/{pid}/check", headers=auth(buyer)))
    assert v["state"] == "exchanged" and v["next"] == "download" and all(v["results"].values())
    assert see(client, pid, seller)["money"] == "paid_out"
    # the buyer opens the very package that was checked
    r = client.get(f"{L}/purchases/{pid}/file", headers=auth(buyer))
    assert r.content == package and r.headers["cache-control"] == "no-store"
    assert ok(client.get(f"{L}/purchases/{pid}/key", headers=auth(buyer))) == {"key_b64": KEY_B64}
    assert hashlib.sha256(held.decrypt(KEY, r.content)).hexdigest() == v["artifact_sha256"] == SHA
    assert ok(client.post(f"{L}/purchases/{pid}/received", headers=auth(buyer)))["history"][-1]["step"] == "downloaded"
    assert [h["step"] for h in see(client, pid, seller)["history"]] == [
        "requested", "deposited", "funded", "check_passed", "exchanged", "downloaded"]
    assert {(n["user_id"], n["kind"]) for n in notes} == {
        (seller.id, "lookthenpay.requested"), (buyer.id, "lookthenpay.deposited"), (buyer.id, "lookthenpay.funded"),
        (buyer.id, "lookthenpay.exchanged"), (seller.id, "lookthenpay.sold")}
    assert all(n["body"] == "" and "Clinic" not in n["title"] for n in notes)


def test_failed_claim_refunds_everything_and_removes_file_and_key(client, db, make_user, tmp_path):
    seller, buyer = make_user(), make_user()
    pid = bought(client, db, seller, buyer, assertions=[*CLAIMS, {"id": "big", "kind": "row_count_at_least", "params": {"min": 301}}])
    v = ok(client.post(f"{L}/purchases/{pid}/check", headers=auth(seller)))
    assert v["state"] == "refunded" and v["results"] == {"rows": True, "cols": True, "full": True, "big": False}
    assert v["package"]["available"] is False and not list((tmp_path / "held").iterdir())
    assert see(client, pid, buyer)["money"] == "refunded"
    calls = providers.get_card_provider().calls
    assert sum(c[1]["amount_minor"] for c in calls if c[0] == "refund") == 25_000 and not [c for c in calls if c[0] == "release"]
    assert client.get(f"{L}/purchases/{pid}/key", headers=auth(buyer)).status_code == 404


def test_only_the_listed_file_is_accepted(client, make_user):
    seller, buyer = make_user(), make_user()
    pid = ask(client, new_listing(client, seller)["id"], buyer)["id"]
    r, _ = hand_over(client, pid, seller, data=CSV + b"x")
    assert r.status_code == 400 and "not the file you listed" in r.json()["detail"]
    # right file, wrong key: refused before anyone can pay
    package = held.encrypt(b"\x08" * 32, CSV)
    ok(client.post(f"{L}/purchases/{pid}/file?offset=0", content=package, headers=auth(seller)))
    r = client.post(f"{L}/purchases/{pid}/file/finish", headers=auth(seller))
    assert r.status_code == 400 and "does not open" in r.json()["detail"]
    # out-of-order piece; then a clean start with a new key works
    assert client.post(f"{L}/purchases/{pid}/file?offset=7", content=b"x", headers=auth(seller)).status_code == 409
    assert ok(hand_over(client, pid, seller)[0])["state"] == "deposited"


def test_a_file_swapped_on_disk_is_never_sold(client, db, make_user):
    seller, buyer = make_user(), make_user()
    pid = bought(client, db, seller, buyer)
    path = held.package_path(service.get_purchase(db, pid).ground_session_id)
    path.write_bytes(held.encrypt(KEY, b"id,dx\nother"))
    r = client.post(f"{L}/purchases/{pid}/check", headers=auth(buyer))
    assert r.status_code == 409 and see(client, pid, buyer)["state"] == "deposited"
    assert ok(client.post(f"{L}/purchases/{pid}/abandon", headers=auth(buyer)))["state"] == "refunded"


def test_no_side_door_to_the_payment(client, db, make_user):
    """The key seal must not be releasable by a member: that alone would satisfy the Deal Card and pay the seller."""
    seller, buyer = make_user(), make_user()
    pid = bought(client, db, seller, buyer)
    p = service.get_purchase(db, pid)
    for who in (seller, buyer):
        assert client.post(f"/v1/seal/{p.key_seal_id}/approve", headers=auth(who)).status_code == 404
        assert client.get(f"/v1/seal/{p.key_seal_id}/payload", headers=auth(who)).status_code == 404
    ms = f"/v1/escrow/deals/{p.deal_id}/milestones/{p.milestone_id}"
    client.post(f"{ms}/deliver", json={}, headers=auth(seller))
    for who in (seller, buyer):
        for act in ("release-on-check", "approve"):
            assert client.post(f"{ms}/{act}", json={}, headers=auth(who)).status_code >= 400
    assert deal_of(db, pid)["milestones"][0]["state"] in ("pending", "delivered")
    # delivering on the Deal Card first does not get in the way of the real check
    assert ok(client.post(f"{L}/purchases/{pid}/check", headers=auth(buyer)))["state"] == "exchanged"


def test_who_may_do_what(client, db, make_user):
    seller, buyer, eve, bot = make_user(), make_user(), make_user(), make_user(is_agent=True)
    lid = new_listing(client, seller)["id"]
    pid = ask(client, lid, buyer)["id"]
    P, X = f"{L}/purchases/{pid}", f"{L}/listings/{lid}"
    outsider = [("get", P), ("get", f"{P}/key"), ("get", f"{P}/file"), ("post", f"{P}/check"), ("post", f"{P}/abandon"),
                ("post", f"{P}/fund"), ("post", f"{P}/file"), ("post", f"{P}/file/finish"), ("post", f"{P}/artifact"),
                ("post", f"{P}/received"), ("post", f"{X}/withdraw"), ("post", f"{X}/relist"), ("delete", X)]
    for method, url in outsider:
        r = getattr(client, method)(url, headers=auth(eve))
        gone = getattr(client, method)(url.replace(pid, "nope").replace(lid, "nope"), headers=auth(eve))
        assert r.status_code == gone.status_code == 404 and r.json() == gone.json(), url  # existence never shows
    assert client.post(f"{P}/deposit", json={"key_b64": KEY_B64}, headers=auth(eve)).status_code == 404
    assert client.patch(X, json={"title": "mine"}, headers=auth(eve)).status_code == 404
    for url in (f"{P}/file", f"{P}/file/finish", f"{P}/artifact"):
        assert client.post(url, headers=auth(buyer)).status_code == 403
    assert client.post(f"{P}/fund", headers=auth(seller)).status_code == 403
    assert client.post(f"{P}/received", headers=auth(seller)).status_code == 403
    for method, url in [("post", f"{L}/listings"), ("post", f"{X}/purchase"), ("post", f"{X}/withdraw"), ("post", f"{P}/check"),
                        ("post", f"{P}/fund"), ("post", f"{P}/abandon"), ("get", f"{P}/key"), ("get", f"{P}/file")]:
        assert getattr(client, method)(url, headers=auth(bot)).status_code in (403, 422), url
    ok(hand_over(client, pid, seller)[0])
    pay(client, db, pid, buyer)
    ok(client.post(f"{P}/check", headers=auth(buyer)))
    assert client.get(f"{P}/key", headers=auth(seller)).status_code == 404
    assert client.get(f"{P}/file", headers=auth(seller)).status_code == 404


def test_edit_withdraw_relist_delete(client, make_user):
    seller, buyer, late = make_user(), make_user(), make_user()
    lid = new_listing(client, seller)["id"]
    X = f"{L}/listings/{lid}"
    pid = ask(client, lid, buyer, revision=1)["id"]
    e = ok(client.patch(X, json={"price_minor": 99_000, "title": "Clinic visits, v2"}, headers=auth(seller)))
    assert e["revision"] == 2 and e["price_minor"] == 99_000 and e["assertions"][0]["id"] == "rows"
    assert see(client, pid, buyer)["price_minor"] == 25_000  # the terms the buyer saw
    r = client.post(f"{X}/purchase", json={"revision": 1}, headers=auth(late))
    assert r.status_code == 409 and "changed this listing" in r.json()["detail"]
    assert ask(client, lid, buyer, revision=1)["id"] == pid  # a second tap is the same purchase
    assert client.delete(X, headers=auth(seller)).status_code == 409
    ok(client.post(f"{X}/withdraw", headers=auth(seller)))
    assert see(client, pid, buyer)["state"] == "cancelled"
    assert client.get(X, headers=auth(buyer)).status_code == 404 and ok(client.get(X, headers=auth(seller)))["state"] == "withdrawn"
    assert client.post(f"{X}/purchase", headers=auth(late)).status_code == 404
    assert ok(client.get(f"{L}/listings?mine=true", headers=auth(seller)))["items"][0]["state"] == "withdrawn"
    ok(client.post(f"{X}/relist", headers=auth(seller)))
    assert ok(client.get(X, headers=auth(late)))["state"] == "listed"
    other = new_listing(client, seller)["id"]
    ok(client.delete(f"{L}/listings/{other}", headers=auth(seller)))
    assert client.get(f"{L}/listings/{other}", headers=auth(seller)).status_code == 404


@pytest.mark.parametrize("over", [
    {"price_minor": 1_000_001}, {"currency": "BTC"}, {"currency": "XXX"}, {"title": "   "}, {"artifact_sha256": "zz"},
    {"descriptor": {"kind": "weapon"}}, {"descriptor": {"surprise": 1}}, {"descriptor": {"description": "x" * 4001}},
    {"descriptor": {"file_size": 300 * 1024 * 1024}}, {"descriptor": {"file_size": True}},
    {"assertions": [{"kind": "sha256_equals", "params": {"sha256": "a" * 64}}]},
    {"descriptor": {"description": "kill yourself"}},
])
def test_listings_that_could_never_be_sold_are_refused_up_front(client, make_user, over):
    r = client.post(f"{L}/listings", json={**LISTING, **over}, headers=auth(make_user()))
    assert r.status_code == 400, r.text


def test_browse_filters_pages_and_hides(client, db, make_user):
    seller, blocked, gone, me = make_user(), make_user(), make_user(), make_user()
    ids = [new_listing(client, seller, title=f"Set {i}", price_minor=1000 + i)["id"] for i in range(5)]
    code = new_listing(client, seller, title="100%_model", descriptor={"kind": "model"})["id"]
    new_listing(client, blocked)
    new_listing(client, gone)
    ok(client.post(f"/v1/moderation/blocks/{me.id}", headers=auth(blocked)), 201)
    gone.status = "banned"
    db.commit()

    def get(qs=""):
        return ok(client.get(f"{L}/listings?{qs}", headers=auth(me)))

    assert {x["id"] for x in get()["items"]} == {*ids, code}
    assert [x["id"] for x in get("kind=model")["items"]] == [code] == [x["id"] for x in get("q=100%25_")["items"]]
    assert [x["price_minor"] for x in get("sort=price_low&limit=2")["items"]] == [1000, 1001]
    seen, cursor = [], 0
    while cursor is not None:
        page = get(f"limit=2&cursor={cursor}")
        seen, cursor = seen + [x["id"] for x in page["items"]], page["next_cursor"]
    assert len(seen) == len(set(seen)) == 6
    theirs = ok(client.get(f"{L}/listings?mine=true", headers=auth(blocked)))["items"][0]["id"]
    for path in ("", "/purchase", "/report"):
        r = client.request("GET" if not path else "POST", f"{L}/listings/{theirs}{path}", headers=auth(me),
                           json={"reason": "spam"} if path == "/report" else None)
        assert r.status_code == 404, path


def test_report_a_listing(client, make_user):
    seller, me = make_user(), make_user()
    lid = new_listing(client, seller)["id"]
    ok(client.post(f"{L}/listings/{lid}/report", json={"reason": "scam", "details": "copied"}, headers=auth(me)))
    assert client.post(f"{L}/listings/{lid}/report", json={"reason": "nonsense"}, headers=auth(me)).status_code == 400
    assert client.post(f"{L}/listings/{lid}/report", json={"reason": "spam"}, headers=auth(seller)).status_code == 400


def test_block_in_the_middle_stops_paying_but_not_leaving(client, make_user):
    seller, buyer = make_user(), make_user()
    pid = ask(client, new_listing(client, seller)["id"], buyer)["id"]
    ok(hand_over(client, pid, seller)[0])
    ok(client.post(f"/v1/moderation/blocks/{buyer.id}", headers=auth(seller)), 201)
    assert client.post(f"{L}/purchases/{pid}/fund", headers=auth(buyer)).status_code == 403
    assert ok(client.post(f"{L}/purchases/{pid}/abandon", headers=auth(buyer)))["state"] == "cancelled"


def test_room_that_cannot_run_decides_nothing(client, db, make_user, monkeypatch):
    seller, buyer = make_user(), make_user()
    pid = bought(client, db, seller, buyer)

    def boom(*a, **k):
        raise RuntimeError("docker at 10.0.0.1 is down")

    monkeypatch.setattr(checker.get_ground(), "check", boom)
    r = client.post(f"{L}/purchases/{pid}/check", headers=auth(buyer))
    assert r.status_code == 409 and "10.0.0.1" not in r.text
    assert see(client, pid, buyer)["state"] == "deposited" and Path(held.base()).exists()


def test_payment_paused_leaves_key_sealed_then_retry_works(client, db, make_user, monkeypatch):
    seller, buyer = make_user(), make_user()
    pid = bought(client, db, seller, buyer)
    real = escrow.release_on_check
    monkeypatch.setattr(escrow, "release_on_check", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("secret detail")))
    v = ok(client.post(f"{L}/purchases/{pid}/check", headers=auth(buyer)))
    assert v["state"] == "exchange_failed" and v["next"] == "retry" and "secret" not in str(v)
    assert client.get(f"{L}/purchases/{pid}/key", headers=auth(buyer)).status_code == 404
    monkeypatch.setattr(escrow, "release_on_check", real)
    assert ok(client.post(f"{L}/purchases/{pid}/check", headers=auth(seller)))["state"] == "exchanged"


def test_claim_catalogue(client, make_user):
    c = ok(client.get(f"{L}/claims", headers=auth(make_user())))
    assert len(c["claims"]) == 14 and c["currencies"] == ["USD", "CAD", "EUR", "GBP"] and "never sees" not in c["notice"]
