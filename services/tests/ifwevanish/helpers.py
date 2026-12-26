"""Clients for the tests: people with vault keys, a browser-like split of a key, and a worker that runs the clock."""
from __future__ import annotations

import base64
import hashlib
import os
from datetime import datetime, timedelta
from types import SimpleNamespace

from agora.core import groups
from agora.modules.ifwevanish import service, watch
from agora.modules.ifwevanish.material import Protection, Share
from agora.modules.vault import api as vault
from agora.modules.vault import protocol, recovery_protocol
from agora.modules.vault import service as vault_service

COPY = b"\x01" * 12 + b"ciphertext-and-tag" * 4
SHA = hashlib.sha256(COPY).hexdigest()
COPY2 = COPY + b"2"
SHA2 = hashlib.sha256(COPY2).hexdigest()
KEY = b"K" * 32
KEY_B64 = base64.b64encode(KEY).decode()
WHERE = {"uri": "https://example.org/model.enc"}
REF = "iwv-test-reference-1"


def connect(db, a, *others) -> None:
    from agora.modules.requests.models import Connection

    for b in others:
        x, y = sorted([a.id, b.id])
        db.add(Connection(user_a=x, user_b=y))
    db.commit()


def give_key(db, user):
    priv, pub = protocol.generate_keypair()
    vault_service.set_key(db, user.id, pub, expected_fingerprint=vault.key_fingerprint(db, user.id), recent_auth=True)
    db.commit()
    return priv


def split(db, agents, k: int, key: bytes = KEY, ref: str = REF, owner=None) -> Protection:
    """What the depositor's browser does (web/src/lib/crypto/recovery.ts makeShareEnvelopes)."""
    check = recovery_protocol.key_check(key)
    pieces = recovery_protocol.split(key, len(agents), k)
    shares = [Share(a.id, protocol.wrap_key(recovery_protocol.share_payload(p, ref, k, check),
                                            vault.public_key(db, a.id)), vault.key_fingerprint(db, a.id))
              for a, p in zip(agents, pieces, strict=True)]
    mine = protocol.wrap_key(key, vault.public_key(db, owner.id)) if owner else None
    return Protection(shares=shares, share_ref=ref, owner_envelope=mine)


def rewrap(db, envelope: dict, priv, recipient, ref: str = REF) -> Share:
    raw = protocol.unwrap_key(envelope, priv)
    assert recovery_protocol.read_share_payload(raw)[1]["owner_id"] == ref
    return Share(recipient.id, protocol.wrap_key(raw, vault.public_key(db, recipient.id)),
                 vault.key_fingerprint(db, recipient.id))


def rebuild(envelopes: list[dict], priv) -> bytes:
    pieces = [recovery_protocol.read_share_payload(protocol.unwrap_key(e, priv)) for e in envelopes]
    key = recovery_protocol.combine([p for p, _ in pieces])
    assert recovery_protocol.key_check(key) == pieces[0][1]["key_check"]
    return key


def world(db, make_user, mode: str = "server", k: int = 2, **kw) -> SimpleNamespace:
    """A lab (admin, second admin, member), three outside agents, an arbiter, a recipient, and one deposit."""
    w = SimpleNamespace(admin=make_user("Ada"), admin2=make_user("Bo"), member=make_user("Cy"),
                        a1=make_user("Agent1"), a2=make_user("Agent2"), a3=make_user("Agent3"),
                        arb=make_user("Arbiter"), cust=make_user("Customer"), other=make_user("Other"))
    w.agents = [w.a1, w.a2, w.a3]
    connect(db, w.admin, *w.agents, w.arb, w.cust)
    w.group = groups.create_group(db, "Small Lab", w.admin.id, [w.admin2.id, w.member.id])
    groups.membership(db, w.group.id, w.admin2.id).role = "admin"
    db.commit()
    w.priv = {u.id: give_key(db, u) for u in [*w.agents, w.cust, w.admin]} if mode == "threshold" else {}
    prot = split(db, w.agents, k, owner=w.admin) if mode == "threshold" else Protection(key_b64=KEY_B64)
    args = {"ciphertext_location": WHERE, "group_id": w.group.id, "arbiter_id": w.arb.id, "heartbeat_days": 30,
                "challenge_days": 14, "recipients": [{"user_id": w.cust.id, "licence_ref": "L-1"}]}
    w.d = service.create_deposit(db, w.admin.id, "Model X", SHA, prot, [a.id for a in w.agents], k, **{**args, **kw})
    db.commit()
    return w


def run_worker(db, start: datetime, days: float, step_hours: int = 12) -> list[str]:
    """The hourly job over `days`, here every 12 hours. Returns the actions in order."""
    out, at, end = [], start, start + timedelta(days=days)
    while at <= end:
        out += [r["action"] for r in watch.check_heartbeats(db, at)]
        at += timedelta(hours=step_hours)
    return out


def notices(db, user, kind: str | None = None) -> list[str]:
    from sqlalchemy import select

    from agora.modules.notifications.models import NotificationItem

    rows = db.execute(select(NotificationItem).where(NotificationItem.user_id == user.id)).scalars()
    return [n.title for n in rows if n.kind.startswith("ifwevanish") and (kind is None or n.kind == kind)]


def random_key() -> bytes:
    return os.urandom(32)
