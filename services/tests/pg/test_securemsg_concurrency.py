"""Postgres races of secure messages: the last two copies acknowledged at once, one retry sent twice at once, parallel
registrations at the device limit, and mail sent while its device is being removed."""
from __future__ import annotations

import os
import threading

import pytest

from agora.core import db as core_db
from agora.core.models import User
from agora.modules.requests import api as requests_api
from agora.modules.securemsg import history, policy, service
from agora.modules.securemsg.models import (
    ACTIVE,
    SecuremsgDelivery,
    SecuremsgDevice,
    SecuremsgKeyEvent,
    SecuremsgMessage,
)
from tests.securemsg.helpers import PgpKey, pgp_message

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")


def _race(*work) -> list:
    barrier, out, lock = threading.Barrier(len(work)), [], threading.Lock()

    def run(fn) -> None:
        s = core_db.session_factory()()
        try:
            barrier.wait()
            res = fn(s)
            s.commit()
        except Exception as exc:  # noqa: BLE001 - collected and asserted on
            s.rollback()
            res = exc
        finally:
            s.close()
        with lock:
            out.append(res)

    threads = [threading.Thread(target=run, args=(fn,)) for fn in work]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


@pytest.fixture
def people(db, monkeypatch):
    monkeypatch.setattr(requests_api, "are_connected", lambda _db, a, b: True)
    users = [User(display_name=n, adult_confirmed=True) for n in ("A", "B")]
    db.add_all(users)
    db.commit()
    return [u.id for u in users]


def _device(db, user_id: str) -> SecuremsgDevice:
    dev = SecuremsgDevice(user_id=user_id, suite="openpgp", state=ACTIVE, fingerprint=os.urandom(32).hex().upper(), openpgp_key="k")
    db.add(dev)
    db.commit()
    return dev


def _send(s, sender: str, device: str, to: list[str], msg: str, ciphertext: str):
    return service.send(s, sender, "openpgp", {"v": 2, "suite": "openpgp", "conv": "conv-abcdefgh", "msg": msg}, "",
                        ciphertext, [{"device_id": d} for d in to], sender_device_id=device)


def test_two_devices_acking_the_last_two_copies_leave_nothing(db, people):
    a, b = people
    da, b1, b2 = _device(db, a).id, _device(db, b).id, _device(db, b).id
    for i in range(15):
        _send(db, a, da, [b1, b2], f"message-{i}", pgp_message(2))
        db.commit()
        ids = {d.recipient_device_id: d.id for d in db.query(SecuremsgDelivery).all()}
        out = _race(lambda s, ids=ids: service.ack(s, b, b1, [ids[b1]]), lambda s, ids=ids: service.ack(s, b, b2, [ids[b2]]))
        db.expire_all()
        assert out == [1, 1] and db.query(SecuremsgMessage).count() == 0


def test_the_same_send_twice_at_once_is_one_message(db, people):
    a, b = people
    da, d_b = _device(db, a).id, _device(db, b).id
    text = pgp_message()
    out = _race(*[lambda s: _send(s, a, da, [d_b], "message-1", text)] * 6)
    assert sorted(r["duplicate"] for r in out) == [False] + [True] * 5
    assert db.query(SecuremsgDelivery).count() == 1


def _register(user_id: str):
    def work(s):
        key = PgpKey()
        c = service.new_challenge(s, user_id, "register")
        proof = key.prove(service.statement("register", user_id, "openpgp", key.fpr, c.nonce))
        return service.register_device(s, user_id, "openpgp", None, key.public(), challenge_id=c.id, proof=proof)[0].state
    return work


def test_parallel_registrations_keep_the_limit_and_one_history(db, people, monkeypatch):
    monkeypatch.setattr(policy, "MAX_DEVICES", 3)
    out = _race(*[_register(people[0]) for _ in range(6)])
    states = sorted(str(x) if isinstance(x, str) else x.code for x in out)
    assert states == ["active", "pending", "pending", "too_many_devices", "too_many_devices", "too_many_devices"]
    assert db.query(SecuremsgKeyEvent).count() == 1 and history.head(db, people[0])[0] == 1


def test_mail_never_outlives_the_device_it_was_for(db, people):
    a, b = people
    da = _device(db, a).id
    for i in range(10):
        d_b = _device(db, b).id
        _race(lambda s, i=i, d=d_b: _send(s, a, da, [d], f"message-{i}", pgp_message()),
              lambda s, d=d_b: service.revoke_device(s, b, d))
        db.expire_all()
        assert db.query(SecuremsgDelivery).count() == db.query(SecuremsgMessage).count() == 0
