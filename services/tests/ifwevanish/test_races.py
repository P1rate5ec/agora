"""Things that happen at the same moment. Real row locks exist only on Postgres (AGORA_TEST_DATABASE_URL)."""
import os
import threading

import pytest
from fastapi import HTTPException

from agora.core import db as core_db
from agora.core.ids import utcnow
from agora.modules.ifwevanish import release, service
from agora.modules.ifwevanish.material import Protection
from tests.ifwevanish.helpers import KEY_B64, SHA, WHERE, run_worker, world

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL"), reason="needs Postgres row locks")


def together(*calls) -> list[str]:
    gate, out = threading.Barrier(len(calls)), [""] * len(calls)

    def go(i, fn):
        with core_db.session_factory()() as s:
            gate.wait()
            try:
                out[i] = str(fn(s))
                s.commit()
            except HTTPException as exc:
                s.rollback()
                out[i] = f"refused {exc.status_code}"

    threads = [threading.Thread(target=go, args=(i, fn)) for i, fn in enumerate(calls)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    return out


def test_last_approval_and_still_here_never_both_win(db, make_user):
    for _ in range(5):
        w = world(db, make_user)
        run_worker(db, utcnow(), 46)
        release.approve_release(db, w.d.id, w.a1.id)
        db.commit()
        did, a2, member = w.d.id, w.a2.id, w.member.id
        out = together(lambda s, d=did, a=a2: release.approve_release(s, d, a).state,
                       lambda s, d=did, m=member: service.heartbeat(s, d, m).state)
        db.expire_all()
        if w.d.state == "released":
            assert out == ["released", "refused 409"]
        else:
            assert w.d.state == "active" and out == ["refused 409", "active"]


def test_two_agents_approving_at_once_both_count(db, make_user):
    w = world(db, make_user)
    run_worker(db, utcnow(), 46)
    db.commit()
    did, ids = w.d.id, (w.a1.id, w.a2.id)
    together(*(lambda s, a=a: release.approve_release(s, did, a).state for a in ids))
    db.expire_all()
    assert w.d.state == "released"


def test_the_same_form_sent_twice_makes_one_deposit(db, make_user):
    w = world(db, make_user)
    admin, agents = w.admin.id, [w.a1.id, w.a2.id]

    def make(s):
        return service.create_deposit(s, admin, "T", SHA, Protection(key_b64=KEY_B64), agents, 2,
                                      ciphertext_location=WHERE, client_ref="double-click").id

    out = together(make, make, make)
    assert len(set(out)) == 1 and not out[0].startswith("refused")
