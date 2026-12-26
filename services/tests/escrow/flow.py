"""Shared steps for the deal-flow tests: people, deals at a given state, partner events, and a Bitcoin stand-in."""
from __future__ import annotations

import hashlib
import json

from agora.core import sideeffects
from agora.modules.escrow import api, compliance, dealcard, providers, service
from tests.conftest import auth

B = "/v1/escrow"


def cfg(**kw):
    """Production defaults (no Agora key) plus what a test needs."""
    compliance.set_config(compliance.EscrowConfig(**kw))


def signed(db, buyer, seller, amounts=(1000,), arbiter=None, card=None, milestones=None, **kw):
    ms = milestones or [{"amount_minor": a, "description": f"step {i + 1}"} for i, a in enumerate(amounts)]
    did = api.create_deal(db, buyer.id, seller.id, "deal", ms, card=card, **kw)["id"]
    if arbiter:
        dealcard.nominate_arbiter(db, did, buyer.id, arbiter.id)
    service.propose(db, did, buyer.id)
    if arbiter:
        dealcard.respond_arbiter(db, did, arbiter.id, True)
    service.sign(db, did, buyer.id)
    service.sign(db, did, seller.id)
    return did


def funded(db, buyer, seller, amounts=(1000,), **kw):
    """Paid on the card rail through the real webhook path."""
    did = signed(db, buyer, seller, amounts, **kw)
    service.fund(db, did, buyer.id)
    hook(db, "funded", hold(db, did), event_id=f"ev_{did}")
    assert service.get_deal(db, did).state == "funded"
    return did


def delivered(db, buyer, seller, amounts=(1000,), **kw):
    did = funded(db, buyer, seller, amounts, **kw)
    for m in service.milestones(db, did):
        service.deliver(db, did, m.id, seller.id, note="done")
    return did


def hold(db, did):
    return service.get_deal(db, did).hold_ref


def hook(db, kind, hold_ref, **data):
    body = json.dumps({"type": kind, "hold_ref": hold_ref, **data}).encode()
    return service.card_webhook(db, body, providers.get_card_provider().sign(body))


def calls(op):
    return [c[1] for c in providers.get_card_provider().calls if c[0] == op]


def steps(db, did):
    return service.milestones(db, did)


def states(db, did):
    return [m.state for m in steps(db, did)]


def pay(db):
    """What runs after the commit: partner calls."""
    sideeffects.drain(db)


def call(client, method, path, who, status=200, **body):
    r = getattr(client, method)(f"{B}{path}", headers=auth(who), **({"json": body} if method != "get" else {}))
    assert r.status_code == status, f"{method} {path}: {r.status_code} {r.text}"
    return r.json()


def told(db, user, kind=None):
    from sqlalchemy import select

    from agora.modules.notifications.models import NotificationItem as Notification

    rows = db.scalars(select(Notification).where(Notification.user_id == user.id)).all()
    return [n for n in rows if kind is None or n.kind == kind]


def seed(name: str) -> bytes:
    return hashlib.sha256(name.encode()).digest()
