"""Two requests at the same moment. Needs Postgres (AGORA_TEST_DATABASE_URL); SQLite runs one writer at a time."""
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException

from agora.core.db import session_factory
from agora.modules.assists import api, rules, service
from agora.modules.assists.models import Assist

T = "Reviewed my mixed-effects model and found the missing random slope; that unblocked the whole revision."
pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")


def together(calls) -> list[int]:
    """Run each call in its own session at once; the status code of each (200 = committed)."""
    gate = threading.Barrier(len(calls))

    def run(call) -> int:
        with session_factory()() as s:
            gate.wait()
            try:
                call(s)
                s.commit()
            except HTTPException as exc:
                s.rollback()
                return exc.status_code
            return 200

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def test_concurrent_gives_stay_within_the_limits(db, make_user):
    a = make_user()
    others = [make_user().id for _ in range(rules.PER_DAY + 3)]
    db.commit()
    codes = together([lambda s, r=r: api.give(s, a.id, r, T) for r in others])
    assert sorted(codes) == [200] * rules.PER_DAY + [429] * 3
    b = make_user()
    c = make_user()
    db.commit()
    codes = together([lambda s: api.give(s, b.id, c.id, T) for _ in range(4)])
    assert sorted(codes) == [200, 409, 409, 409]


def test_two_way_gives_at_once_are_both_flagged(db, make_user):
    a, b = make_user(), make_user()
    db.commit()
    assert together([lambda s: api.give(s, a.id, b.id, T), lambda s: api.give(s, b.id, a.id, T)]) == [200, 200]
    db.expire_all()
    assert [r.reciprocal for r in db.query(Assist).all()] == [True, True]


def test_accept_and_withdraw_at_once_only_one_wins(db, make_user):
    for _ in range(5):
        a, b = make_user(), make_user()
        aid = api.give(db, a.id, b.id, T)["id"]
        db.commit()
        codes = together([lambda s, i=aid, u=b.id: service.respond(s, i, u, True),
                          lambda s, i=aid, u=a.id: service.withdraw(s, i, u)])
        won, lost = sorted(codes)
        assert won == 200 and lost in (404, 409)
