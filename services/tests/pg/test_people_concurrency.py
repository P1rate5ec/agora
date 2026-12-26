"""Two people acting at the same moment in Outside Ear, Over My Shoulder, the Anomaly Drawer and Unfinished Business."""
from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from agora.core import db as core_db
from agora.modules.anomaly import matches as anomaly_matches
from agora.modules.anomaly import service as anomaly
from agora.modules.anomaly.models import AnomalyEntry, AnomalyMatch
from agora.modules.handover import offers, stalled
from agora.modules.handover.models import HandoverMatch, HandoverProject
from agora.modules.outsideear import conversations as ear_conv
from agora.modules.outsideear import service as ear
from agora.modules.outsideear.models import Conversation, EarRequest, Offer
from agora.modules.overmyshoulder import service as oms
from agora.modules.overmyshoulder.models import HelpRequest
from tests.anomaly.helpers import pair
from tests.outsideear.helpers import SITUATION, _ask, no_delay, world  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
Step = Callable[[Any], Any]


def overlap(first: Step, second: Step) -> Any:
    """`second` starts while `first` has written but not committed. Returns what `second` returned or raised."""
    a, out = core_db.session_factory()(), []

    def run() -> None:
        b = core_db.session_factory()()
        try:
            out.append(second(b))
            b.commit()
        except Exception as exc:  # noqa: BLE001 - returned to the test
            b.rollback()
            out.append(exc)
        finally:
            b.close()

    try:
        first(a)
        a.flush()
        t = threading.Thread(target=run)
        t.start()
        time.sleep(0.4)
        a.commit()
        t.join(20)
        assert not t.is_alive()
    finally:
        a.close()
    return out[0]


def _refused(res: Any, *codes: int) -> None:
    assert isinstance(res, HTTPException) and res.status_code in codes, res


# ---- Unfinished Business
@pytest.fixture
def deal(db, make_user):
    from agora.core import groups as cg

    admin, person = make_user("Ada"), make_user("Finn")
    g = cg.create_group(db, "Lab", admin.id)
    p = stalled.create(db, g.id, admin.id, "Screen", "Half done", ["CRISPR"], "authorship", True, True)
    db.commit()
    m = offers.offer_to_finish(db, p["id"], person.id)
    db.commit()
    return admin.id, person.id, p["id"], m["id"]


def test_new_terms_cannot_replace_terms_being_accepted(db, deal):
    admin, person, pid, mid = deal
    stalled.propose_terms(db, pid, mid, admin, "First author")
    db.commit()
    res = overlap(lambda s: offers.answer_terms(s, mid, person, True, 1), lambda s: stalled.propose_terms(s, pid, mid, admin, "Nothing"))
    _refused(res, 409)
    db.expire_all()
    m = db.get(HandoverMatch, mid)
    assert (m.status, m.terms, db.get(HandoverProject, pid).status) == ("agreed", "First author", "agreed")


def test_closing_keeps_an_agreement_made_at_the_same_moment(db, deal):
    admin, person, pid, mid = deal
    stalled.propose_terms(db, pid, mid, admin, "First author")
    db.commit()
    overlap(lambda s: offers.answer_terms(s, mid, person, True, 1), lambda s: stalled.close(s, pid, admin))
    db.expire_all()
    assert db.get(HandoverMatch, mid).status == "agreed"


def test_someone_who_steps_back_gets_no_terms(db, deal):
    admin, person, pid, mid = deal
    _refused(overlap(lambda s: offers.express_interest(s, mid, person, False), lambda s: stalled.propose_terms(s, pid, mid, admin, "x")), 409)
    db.expire_all()
    assert db.get(HandoverMatch, mid).status == "declined"


def test_offering_twice_at_once_is_one_offer(db, deal, make_user):
    _, _, pid, _ = deal
    u = make_user("Twice").id
    _refused(overlap(lambda s: offers.offer_to_finish(s, pid, u), lambda s: offers.offer_to_finish(s, pid, u)), 409)
    assert len(db.execute(select(HandoverMatch).where(HandoverMatch.user_id == u)).scalars().all()) == 1


# ---- Over My Shoulder
@pytest.fixture
def bench(db, make_user):
    r, h1, h2 = make_user("Rita"), make_user("Hal"), make_user("Hetty")
    for h in (h1, h2):
        oms.upsert_helper(db, h.id, "", ["confocal"], ["en"], "UTC", [])
        oms.set_on_call(db, h.id, 60)
    req = oms.create_request(db, r.id, "confocal", "no signal")
    db.commit()
    return r.id, h1.id, h2.id, req.id


def test_one_helper_gets_the_call(db, bench):
    _, h1, h2, rid = bench
    _refused(overlap(lambda s: oms.accept(s, rid, h1), lambda s: oms.accept(s, rid, h2)), 409)
    db.expire_all()
    assert db.get(HelpRequest, rid).helper_id == h1


def test_taking_back_recording_consent_is_not_undone_by_the_other_person(db, bench):
    r, h1, _, rid = bench
    oms.accept(db, rid, h1)
    oms.set_recording_consent(db, rid, r, True)
    db.commit()
    overlap(lambda s: oms.set_recording_consent(s, rid, r, False), lambda s: oms.set_recording_consent(s, rid, h1, True))
    db.expire_all()
    assert db.get(HelpRequest, rid).recording_consent == {r: False, h1: True}
    overlap(lambda s: oms.acknowledge_camera(s, rid, r), lambda s: oms.acknowledge_camera(s, rid, h1))
    db.expire_all()
    assert db.get(HelpRequest, rid).camera_ack == {r: True, h1: True}


# ---- Outside Ear
def _two_offers(client, world, db):  # noqa: F811
    from agora.modules.outsideear import timing

    rid = _ask(client, world)["id"]
    first, second = world["adv"]["clean"].id, world["adv"]["group"].id
    db.add(Offer(request_id=rid, adviser_id=second, visible_at=timing.utcnow()))
    db.commit()
    ids = {o.adviser_id: o.id for o in db.execute(select(Offer).where(Offer.request_id == rid)).scalars()}
    return rid, (first, ids[first]), (second, ids[second])


def test_one_adviser_gets_the_question(client, world, db):  # noqa: F811
    rid, (u1, o1), (u2, o2) = _two_offers(client, world, db)
    _refused(overlap(lambda s: ear_conv.respond_offer(s, u1, o1, True), lambda s: ear_conv.respond_offer(s, u2, o2, True)), 404)
    assert db.execute(select(Conversation).where(Conversation.request_id == rid)).scalar_one().adviser_id == u1


def test_withdrawing_while_it_is_accepted_ends_it(client, world, db):  # noqa: F811
    rid, (u1, o1), _ = _two_offers(client, world, db)
    res = overlap(lambda s: ear_conv.respond_offer(s, u1, o1, True), lambda s: ear.close_request(s, world["req"].id, rid))
    assert res is None
    assert db.execute(select(Conversation).where(Conversation.request_id == rid)).scalar_one().status == "closed"
    rid, (u1, o1), _ = _two_offers(client, world, db)
    _refused(overlap(lambda s: ear.close_request(s, world["req"].id, rid), lambda s: ear_conv.respond_offer(s, u1, o1, True)), 404)


def test_a_fourth_question_cannot_slip_in(client, world, db):  # noqa: F811
    uid = world["req"].id
    for _ in range(2):
        _ask(client, world)

    def ask(s: Any) -> Any:
        return ear.create_request(s, uid, SITUATION, "authorship", [])

    _refused(overlap(ask, ask), 409)
    assert len(db.execute(select(EarRequest).where(EarRequest.requester_id == uid)).scalars().all()) == 3


# ---- Anomaly Drawer
def test_leaving_after_the_other_side_answered_ends_the_introduction(client, db, make_user):
    a, b = make_user(), make_user()
    mid = pair(client, db, a, b)
    m = db.get(AnomalyMatch, mid)
    anomaly_matches.consent(db, m, a.id, True)
    db.commit()
    entry = m.entry_a if m.user_a == a.id else m.entry_b

    def yes(s: Any) -> None:
        anomaly_matches.consent(s, s.get(AnomalyMatch, mid, with_for_update=True), b.id, True)

    overlap(yes, lambda s: anomaly.delete(s, s.get(AnomalyEntry, entry)))
    db.expire_all()
    assert db.get(AnomalyMatch, mid).status == "closed"
