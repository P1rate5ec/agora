"""Postgres races: real threads with separate sessions, started together. Skipped without Postgres."""
from __future__ import annotations

import os
import threading

import pytest
from sqlalchemy import func, select

from agora.core import db as core_db
from agora.core import groups as cg
from agora.modules.tally import inbox, service
from agora.modules.tally.models import TallyAnswer, TallyDelivery, TallyQuestion

from .helpers import Q, ask, group, old, world

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")


def _race(works: list) -> list[int]:
    barrier, out, lock = threading.Barrier(len(works)), [], threading.Lock()

    def run(work) -> None:
        s = core_db.session_factory()()
        try:
            barrier.wait()
            work(s)
            s.commit()
            res = 200
        except Exception as exc:  # noqa: BLE001 - collected and asserted on
            s.rollback()
            res = getattr(exc, "status_code", 500)
        finally:
            s.close()
        with lock:
            out.append(res)

    threads = [threading.Thread(target=run, args=(w,)) for w in works]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return sorted(out)


def _count(db, model) -> int:
    db.expire_all()
    return db.scalar(select(func.count()).select_from(model))


def test_many_members_of_one_group_decide_at_once(client, db, make_user):
    asker, members, gids = world(db, make_user, n=1)
    people = [members[0], *(make_user(f"Colleague {i}") for i in range(5))]
    for u in people[1:]:
        cg.add_member(db, gids[0], u.id)
    db.commit()
    old(db, gids[0])
    ask(client, db, asker)
    did = db.scalars(select(TallyDelivery.id)).one()
    out = _race([lambda s, u=u: inbox.respond(s, did, u.id, "count") for u in people])
    assert out == [200, 409, 409, 409, 409, 409] and _count(db, TallyAnswer) == 1


def test_one_person_answers_for_two_groups_at_once(client, db, make_user):
    asker, members, _ = world(db, make_user, n=1)
    group(db, "Second lab", members[0])
    ask(client, db, asker)
    ids = db.scalars(select(TallyDelivery.id)).all()
    out = _race([lambda s, d=d: inbox.respond(s, d, members[0].id, "count") for d in ids])
    assert out == [200, 409] and _count(db, TallyAnswer) == 1


def test_answering_while_the_asker_withdraws_leaves_nothing_behind(client, db, make_user):
    asker, _members, _ = world(db, make_user, n=4)
    qid = ask(client, db, asker)
    rows = dict(db.execute(select(TallyDelivery.group_id, TallyDelivery.id)).all())
    who = {gid: cg.member_ids(db, gid)[0] for gid in rows}
    out = _race([lambda s: service.withdraw(s, qid, asker.id),
                 *(lambda s, g=g: inbox.respond(s, rows[g], who[g], "count") for g in rows)])
    assert 500 not in out
    assert [_count(db, m) for m in (TallyQuestion, TallyDelivery, TallyAnswer)] == [0, 0, 0]


def test_double_click_asks_once(client, db, make_user):
    asker, _, _ = world(db, make_user, n=1)
    out = _race([lambda s: service.ask(s, asker.id, Q, []) for _ in range(4)])
    assert out == [200, 409, 409, 409] and _count(db, TallyQuestion) == 1
