"""Shared by the payments tests: signed provider events through the real webhook route, and a small group."""
import json

from agora.core import groups
from agora.core.ids import utcnow
from agora.modules.payments import checkout as co
from agora.modules.payments import integrity, ledger
from agora.modules.payments.models import Checkout
from agora.modules.payments.providers import get_provider
from tests.conftest import auth

THIS = utcnow().strftime("%Y-%m")
API = "/v1/payments"


def event(client, checkout: Checkout | dict, kind: str, eid: str, amount=None, **extra):
    """Deliver a signed event for a checkout and return the HTTP response."""
    get = checkout.get if isinstance(checkout, dict) else lambda k: getattr(checkout, "id" if k == "checkout_id" else k)
    body = {"id": eid, "kind": kind, "checkout_id": get("checkout_id"), "currency": get("currency"),
            "amount_minor": get("amount_minor") if kind == "paid" and amount is None else amount, **extra}
    raw = json.dumps(body).encode()
    return client.post(f"{API}/webhooks/fake", content=raw, headers={"x-fake-signature": get_provider("fake").sign(raw)})


def paid_topup(client, db, wallet_id, payer, amount=1000, **extra) -> dict:
    c = co.create_checkout(db, wallet_id, payer.id, amount, "card")
    db.commit()
    assert event(client, c, "paid", f"paid-{c['checkout_id']}", **extra).status_code == 200
    db.expire_all()
    return c


def group_of(db, make_user, n=3):
    users = [make_user(f"M{i}") for i in range(n)]
    g = groups.create_group(db, "Lab", users[0].id, [u.id for u in users[1:]])
    db.commit()
    return g, users


def wallet(db, kind, owner_id, currency="USD") -> str:
    w = ledger.get_or_create(db, kind, owner_id, currency).id
    db.commit()
    return w


def balance(db, wallet_id) -> int:
    db.expire_all()
    return ledger.balance(db, wallet_id)


def assert_sound(db):
    db.expire_all()
    out = integrity.check(db)
    assert out["ok"], out
    return out


def call(client, method, path, user, **kw):
    return client.request(method, f"{API}{path}", headers=auth(user), **kw)
