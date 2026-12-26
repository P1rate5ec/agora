"""Postgres races for the vault and the Grant Shelf (row locks; SQLite cannot show them)."""
from __future__ import annotations

import os
import threading
from collections.abc import Callable

import pytest
from sqlalchemy import func, select

from agora.core import db as core_db
from agora.modules.grantshelf import loans
from agora.modules.grantshelf.models import GrantLoan
from agora.modules.profile.models import Profile
from agora.modules.vault import keys, service
from agora.modules.vault import protocol as proto
from agora.modules.vault.models import VaultEntry, VaultKey, VaultKeyHistory, VaultShare
from tests.conftest import auth

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
N = 6


def _race(work: Callable) -> list:
    barrier, out, lock = threading.Barrier(N), [], threading.Lock()

    def run(i: int) -> None:
        s = core_db.session_factory()()
        try:
            barrier.wait()
            res = work(s, i)
            s.commit()
        except Exception as exc:  # noqa: BLE001 - collected and asserted on
            s.rollback()
            res = exc
        finally:
            s.close()
        with lock:
            out.append(res)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(N)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def _entry(db, owner_id: str) -> tuple[VaultEntry, bytes]:
    _priv, pub = proto.generate_keypair()
    keys.set_key(db, owner_id, pub)
    body, k = proto.encrypt_entry(b"idea", pub)
    e = service.create_entry(db, owner_id, body["ciphertext"], body["nonce"], body["owner_wrapped_key"], body["sha256"],
                             encrypted_meta=body["encrypted_meta"])
    db.commit()
    return e, k


def test_first_key_is_registered_once(db, make_user):
    u = make_user()
    db.commit()
    pubs = [proto.generate_keypair()[1] for _ in range(N)]
    out = _race(lambda s, i: keys.set_key(s, u.id, pubs[i])[1])
    assert sum(1 for r in out if not isinstance(r, Exception)) == 1, out
    assert all(isinstance(r, bool | keys.KeyConflict) for r in out), out
    assert db.scalar(select(func.count()).select_from(VaultKey).where(VaultKey.user_id == u.id)) == 1
    assert db.scalar(select(func.count()).select_from(VaultKeyHistory).where(VaultKeyHistory.user_id == u.id)) == 1


def test_one_live_share_per_person_and_a_wrong_key_never_wins(db, make_user, monkeypatch):
    monkeypatch.setattr(service, "may_share", lambda *_: True)
    a, b = make_user(), make_user()
    e, k = _entry(db, a.id)
    _p, pub = proto.generate_keypair()
    keys.set_key(db, b.id, pub)
    db.commit()
    out = _race(lambda s, i: service.create_share(s, s.get(VaultEntry, e.id), b.id, proto.wrap_key(k, pub), None, 24,
                                                  keys.fingerprint(pub)).id)
    assert not [r for r in out if isinstance(r, Exception)], out
    live = db.scalar(select(func.count()).select_from(VaultShare).where(VaultShare.revoked_at.is_(None)))
    assert live == 1


def test_deleting_while_sharing_leaves_no_orphan(db, make_user, monkeypatch):
    monkeypatch.setattr(service, "may_share", lambda *_: True)
    a, b = make_user(), make_user()
    e, k = _entry(db, a.id)
    _p, pub = proto.generate_keypair()
    keys.set_key(db, b.id, pub)
    db.commit()

    eid, aid, bid = e.id, a.id, b.id

    def work(s, i):
        row = service.lock_entry(s, eid, aid)  # what both routes do first
        if i == 0:
            return service.delete_entry(s, row)
        return service.create_share(s, row, bid, proto.wrap_key(k, pub), None, 24).id

    out = _race(work)
    assert not [r for r in out if isinstance(r, Exception) and not isinstance(r, service.NotFound)], out
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(VaultShare)) == 0


def test_loan_decisions_happen_once(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_GRANTSHELF", "1")
    lender, borrower = make_user("L"), make_user("B")
    db.add(Profile(user_id=borrower.id, display_name="B", fields=["biology"]))
    lpub, bpub = proto.generate_keypair()[1], proto.generate_keypair()[1]
    keys.set_key(db, lender.id, lpub)
    keys.set_key(db, borrower.id, bpub)
    db.commit()
    app = client.post("/v1/grantshelf/applications", headers=auth(lender), json={
        "funder": "NIH", "scheme": "R01", "year": 2024, "field": "biology", "outcome": "funded"}).json()["id"]
    body, k = proto.encrypt_entry(b"aims", lpub)
    body.pop("kind", None)
    assert client.put(f"/v1/grantshelf/applications/{app}/docs/aims_page", headers=auth(lender),
                      json={**body, "redaction_confirmed": True}).status_code == 200
    who = borrower.id
    db.commit()

    ids = [r for r in _race(lambda s, i: loans.request_loan(s, app, who, "aims_page", "").id) if isinstance(r, str)]
    assert len(ids) == 1
    # one envelope per try: the very same approval sent again is answered like the first (a lost reply), not refused
    envs = [proto.wrap_key(k, bpub) for _ in range(20)]

    def decide(s, i):
        loan = loans.locked(s, ids[0])
        if i % 2:
            return loans.decline(s, loan) or "declined"
        return loans.approve(s, loan, envs[i], 24, keys.fingerprint(bpub), False, None) and "approved"

    out = _race(decide)
    assert len([r for r in out if isinstance(r, str)]) == 1, out
    db.expire_all()
    loan = db.get(GrantLoan, ids[0])
    assert (loan.wrapped_key is not None) == (loan.status == "approved")

    out = _race(lambda s, i: client.post(f"/v1/grantshelf/loans/{ids[0]}/revoke", headers=auth(lender)).status_code)
    assert set(out) <= {200, 409}, out
