"""Real concurrent requests. Row locks only exist on Postgres: run with AGORA_TEST_DATABASE_URL set."""
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi import HTTPException

from agora.core import db as core_db
from agora.modules.proam import claims, delivery
from agora.modules.proam.models import PAClaim, PACredit

from .helpers import assigned, new_request, profile, send

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL"), reason="needs Postgres")


def _together(*calls) -> list[str]:
    gate = Barrier(len(calls))

    def run(call):
        with core_db.session_factory()() as s:
            gate.wait()
            try:
                call(s)
                s.commit()
                return "ok"
            except HTTPException as exc:
                s.rollback()
                return str(exc.status_code)

    with ThreadPoolExecutor(len(calls)) as pool:
        return sorted(pool.map(run, calls))


def test_two_people_cannot_both_get_the_last_place(client, make_user, db):
    sci, a, b = make_user("Sci"), make_user("A"), make_user("B")
    profile(client, a)
    profile(client, b)
    rid = new_request(client, sci, max_takers=1)
    got = _together(lambda s: claims.claim(s, rid, a.id, ""), lambda s: claims.claim(s, rid, b.id, ""))
    assert got == ["409", "ok"]
    assert db.query(PAClaim).count() == 1


def test_two_accepts_give_one_credit(client, make_user, db):
    sci, hob = make_user("Sci"), make_user("Hob")
    _, cid = assigned(client, sci, hob)
    sid = send(client, cid, hob)

    def accept(s):
        delivery.decide(s, sid, sci.id, True, "")

    assert _together(accept, accept) == ["409", "ok"]
    assert db.query(PACredit).count() == 1


def test_withdraw_against_accept_has_one_winner(client, make_user, db):
    sci, hob = make_user("Sci"), make_user("Hob")
    _, cid = assigned(client, sci, hob)
    sid = send(client, cid, hob)
    got = _together(lambda s: delivery.decide(s, sid, sci.id, True, ""), lambda s: claims.withdraw(s, cid, hob.id))
    assert got == ["409", "ok"]
