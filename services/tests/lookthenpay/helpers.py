"""Shared steps for the Look, Then Pay tests: everything a person does goes through HTTP."""
import base64
import hashlib

from agora.modules.escrow import api as escrow
from agora.modules.lookthenpay import held, service
from tests.conftest import auth

L = "/v1/lookthenpay"
CSV = ("id,age,dx,seen\n" + "".join(f"{i},{20 + i % 60},E{i % 9},2026-01-{1 + i % 28:02d}\n" for i in range(300))).encode()
SHA = hashlib.sha256(CSV).hexdigest()
KEY = b"\x07" * 32
KEY_B64 = base64.b64encode(KEY).decode()
CLAIMS = [{"id": "rows", "kind": "row_count_at_least", "params": {"min": 300}},
          {"id": "cols", "kind": "columns_include", "params": {"columns": ["id", "dx"]}},
          {"id": "full", "kind": "no_missing_values", "params": {}}]
LISTING = {"title": "Clinic visits 2026", "descriptor": {"description": "Visits by age and diagnosis", "kind": "dataset",
                                                         "licence": "internal research"},
           "assertions": CLAIMS, "artifact_sha256": SHA, "price_minor": 25_000, "currency": "EUR"}


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def new_listing(client, seller, **over):
    return ok(client.post(f"{L}/listings", json={**LISTING, **over}, headers=auth(seller)))


def ask(client, listing_id, buyer, **body):
    return ok(client.post(f"{L}/listings/{listing_id}/purchase", json=body, headers=auth(buyer)))


def hand_over(client, pid, seller, data=CSV, piece=5000):
    ok(client.post(f"{L}/purchases/{pid}/deposit", json={"key_b64": KEY_B64}, headers=auth(seller)))
    package = held.encrypt(KEY, data)
    for at in range(0, len(package), piece):
        out = ok(client.post(f"{L}/purchases/{pid}/file?offset={at}", content=package[at:at + piece], headers=auth(seller)))
    assert out["received"] == len(package)
    return client.post(f"{L}/purchases/{pid}/file/finish", headers=auth(seller)), package


def pay(client, db, pid, buyer):
    ok(client.post(f"{L}/purchases/{pid}/fund", headers=auth(buyer)))
    db.expire_all()
    escrow.mark_funded(db, service.get_purchase(db, pid).deal_id)
    db.commit()


def bought(client, db, seller, buyer, **over):
    """A purchase with the file handed over and the payment confirmed."""
    pid = ask(client, new_listing(client, seller, **over)["id"], buyer)["id"]
    ok(hand_over(client, pid, seller)[0])
    pay(client, db, pid, buyer)
    return pid


def see(client, pid, who):
    return ok(client.get(f"{L}/purchases/{pid}", headers=auth(who)))


def deal_of(db, pid):
    db.expire_all()
    return escrow.deal_status(db, service.get_purchase(db, pid).deal_id)
