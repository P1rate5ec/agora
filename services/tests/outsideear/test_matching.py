"""Who is offered a question: ties, named people, seniority, races, expiry and new advisers."""
from datetime import UTC, datetime, timedelta

import pytest

from agora.core.models import GroupMember, User
from agora.modules.integrations.models import IntegrationWork
from agora.modules.moderation.models import Block
from agora.modules.outsideear import conversations, lifecycle, service, ties, timing
from agora.modules.outsideear.models import Adviser, Conversation, EarRequest, Offer
from agora.modules.profile.models import Persona, Profile
from tests.conftest import auth
from tests.outsideear.helpers import SITUATION, TOPICS, _ask, _match, _offered, _setup

V = "/v1/outsideear"


@pytest.mark.parametrize("named", ["Senior clean", "Dr. Senior Clean", "Prof. Clean, Senior", "clean", "SENIOR  CLÉAN",
                                   "Senior Q. Clean", "clean@inst-clean.org", "inst-clean.org", "https://www.inst-clean.org/people"])
def test_a_named_adviser_is_kept_out_however_the_name_is_written(client, world, named):
    _ask(client, world, parties=(named, "boss@uni-boss.edu"))
    assert "clean" not in _offered(client, world)


@pytest.mark.parametrize("named", ["Dr Boss", "Boss, Big", "0000-0000-0000-0002", "https://orcid.org/0000-0000-0000-0002"])
def test_people_tied_to_a_named_person_are_kept_out(client, world, named):
    _ask(client, world, parties=(named,))
    assert _offered(client, world) == {"clean"}


def _post(client, w, **body):
    r = client.post(f"{V}/requests", json={"situation": SITUATION, "topics": TOPICS, **body}, headers=auth(w["req"]))
    assert r.status_code == 201, r.text
    return r.json()


def test_people_picked_by_name_are_kept_out_and_never_shown(client, world, db):
    view = _post(client, world, named_people=[world["boss"].id, "no-such-id"])
    assert _offered(client, world) == {"clean"}
    assert world["boss"].id not in str(view)
    assert world["boss"].id not in db.get(EarRequest, view["id"]).named_parties_enc


def test_people_the_asker_blocked_count_as_named(client, world, db):
    db.add(Block(blocker_id=world["req"].id, blocked_id=world["boss"].id))
    db.commit()
    _post(client, world)
    assert _offered(client, world) == {"clean"}


def test_an_adviser_named_in_the_text_is_not_offered_it(client, world):
    _post(client, world, situation=SITUATION + " Dr. Clean, Senior told me to accept it.", named_parties=["boss@uni-boss.edu"])
    assert _offered(client, world) == set()


def test_a_former_shared_group_and_an_open_request_are_ties(client, world, db):
    from agora.modules.requests.models import ConnectRequest

    clean, req = world["adv"]["clean"], world["req"]
    db.add(GroupMember(group_id="old", user_id=clean.id, left_at=datetime.now(UTC)))
    db.add(GroupMember(group_id="old", user_id=req.id, left_at=datetime.now(UTC)))
    db.commit()
    assert ties.TieInfo(db).tied(clean.id, req.id)
    db.query(GroupMember).filter_by(group_id="old").delete()
    db.commit()
    assert not ties.TieInfo(db).tied(clean.id, req.id)
    db.add(ConnectRequest(from_user_id=req.id, to_user_id=clean.id, note="hi", status="pending"))
    db.commit()
    assert ties.TieInfo(db).tied(clean.id, req.id)


# ---------------------------------------------------------------- seniority
def _volunteer(client, u, **kw):
    return client.put(f"{V}/adviser", json={"topics": ["authorship disputes"], **kw}, headers=auth(u))


def test_a_self_declared_adviser_is_marked_and_only_asked_when_the_asker_allows_it(client, world, db, make_user):
    u = make_user("Self Said", email="self@inst-self.org")
    _setup(db, u, "SelfPen", "faculty")
    view = _volunteer(client, u).json()
    assert view["verified"] is False and "not checked" in view["basis"]
    world["adv"]["self"] = u
    _ask(client, world)
    assert _offered(client, world) == {"clean"}
    db.query(EarRequest).delete()
    db.query(Offer).delete()
    db.commit()
    _post(client, world, named_parties=["boss@uni-boss.edu", "inst-clean.org"], verified_only=False)
    [off] = client.get(f"{V}/offers", headers=auth(u)).json()
    cid = client.post(f"{V}/offers/{off['offer_id']}/respond", json={"accept": True}, headers=auth(u)).json()["conversation_id"]
    face = client.get(f"{V}/conversations/{cid}", headers=auth(world["req"])).json()["counterpart"]
    assert face["verified"] is False and "not checked" in face["basis"]


@pytest.mark.parametrize("source,unverified,first,count,ok", [
    ("openalex", False, 2005, 12, True), ("openalex", True, 2005, 12, False), ("orcid", False, 2005, 12, False),
    ("openalex", False, datetime.now(UTC).year - 3, 12, False), ("openalex", False, 2005, 4, False)])
def test_a_long_record_on_a_verified_identity_counts_as_senior(client, db, make_user, source, unverified, first, count, ok):
    u = make_user("Record Holder", orcid="0000-0002-0000-0009")
    _setup(db, u, "RecordPen", "faculty")
    for i in range(count):
        db.add(IntegrationWork(user_id=u.id, source=source, external_id=f"W{i}", doi=f"10.9/{i}", title="t", coauthor_keys=[],
                               year=first + (i % 2), unverified=unverified))
    db.commit()
    assert _volunteer(client, u).json()["verified"] is ok


def test_an_adviser_who_is_no_longer_senior_gets_nothing(client, world, db):
    db.query(Profile).filter_by(user_id=world["adv"]["clean"].id).one().career_stage = "phd_student"
    db.commit()
    _ask(client, world)
    assert _offered(client, world) == set()


# ---------------------------------------------------------------- one conversation, ever
def _two_offered(client, world, db):
    _ask(client, world, parties=())
    names = sorted(_offered(client, world))
    assert len(names) >= 2
    return [world["adv"][n] for n in names]


def test_the_second_adviser_to_accept_finds_nothing(client, world, db):
    a, b, *_ = _two_offered(client, world, db)
    offs = [client.get(f"{V}/offers", headers=auth(u)).json()[0]["offer_id"] for u in (a, b)]
    assert client.post(f"{V}/offers/{offs[0]}/respond", json={"accept": True}, headers=auth(a)).status_code == 200
    late = client.post(f"{V}/offers/{offs[1]}/respond", json={"accept": True}, headers=auth(b))
    assert (late.status_code, late.json()) == (404, {"detail": "not found"})
    assert db.query(Conversation).count() == 1
    [mine] = client.get(f"{V}/requests", headers=auth(world["req"])).json()
    assert mine["status"] == "matched"


def test_an_accept_that_read_a_stale_row_still_loses(client, world, db, monkeypatch):
    """Both advisers passed the first check before either wrote: the update decides, and the loser changes nothing."""
    a, b, *_ = _two_offered(client, world, db)
    offs = {u.id: db.query(Offer).filter_by(adviser_id=u.id).one().id for u in (a, b)}
    real = service.live_offer

    def slow(db_, user_id, offer_id):
        got = real(db_, user_id, offer_id)
        if user_id == b.id:  # a's accept lands between b's check and b's write
            monkeypatch.setattr(service, "live_offer", real)
            conversations.respond_offer(db_, a.id, offs[a.id], True)
        return got

    monkeypatch.setattr(service, "live_offer", slow)
    from agora.core.errors import NotFound

    with pytest.raises(NotFound):
        conversations.respond_offer(db, b.id, offs[b.id], True)
    db.commit()
    assert [c.adviser_id for c in db.query(Conversation).all()] == [a.id]


def test_the_database_refuses_a_second_conversation(client, world, db):
    from sqlalchemy.exc import IntegrityError

    cid, _ = _match(client, world)
    c = db.get(Conversation, cid)
    db.add(Conversation(request_id=c.request_id, requester_id="x", adviser_id="y", requester_pid="a", adviser_pid="b",
                        month="2026-01", expires_at=datetime.now(UTC)))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_an_adviser_holds_at_most_three_waiting_questions(client, world, db, make_user):
    clean = world["adv"]["clean"]
    for name, other in world["adv"].items():
        if name != "clean":
            assert client.delete(f"{V}/adviser", headers=auth(other)).status_code < 300
    for i in range(5):
        u = make_user(f"Asker {i}", email=f"a{i}@inst-ask{i}.org")
        client.post(f"{V}/requests", json={"situation": SITUATION, "topics": TOPICS}, headers=auth(u))
    assert len(client.get(f"{V}/offers", headers=auth(clean)).json()) == 3


def test_capacity_survives_erasure(client, world, db):
    clean = world["adv"]["clean"]
    _volunteer(client, clean, monthly_capacity=1)
    cid, _ = _match(client, world)
    conversations.forget(db, db.get(Conversation, cid))
    db.commit()
    assert client.get(f"{V}/adviser/me", headers=auth(clean)).json()["used_this_month"] == 1
    _ask(client, world)
    assert _offered(client, world) == set()


# ---------------------------------------------------------------- expiry and looking again
def test_silent_offers_expire_and_move_on(client, world, db):
    view = _ask(client, world)
    off = db.query(Offer).filter_by(adviser_id=world["adv"]["clean"].id).one()
    off.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()
    assert client.get(f"{V}/offers", headers=auth(world["adv"]["clean"])).json() == []
    lifecycle.tick(db)
    db.commit()
    db.expire_all()
    assert off.status == "expired" and db.get(EarRequest, view["id"]).status == "no_match"


def test_a_new_adviser_is_found_for_a_waiting_question(client, world, db, make_user):
    view = _ask(client, world, parties=("boss@uni-boss.edu", "inst-clean.org"))
    assert db.get(EarRequest, view["id"]).status == "no_match"
    late = make_user("Late Comer", email="late@inst-late.org")
    _setup(db, late, "LatePen", "faculty", checked=True)
    _volunteer(client, late)
    assert lifecycle.keep_looking(db) == 1
    db.commit()
    assert len(client.get(f"{V}/offers", headers=auth(late)).json()) == 1


def test_a_pass_never_puts_the_question_before_more_than_three_at_once_or_nine_in_all(client, world, db, make_user):
    for i in range(12):
        u = make_user(f"Extra Person{i}", email=f"e{i}@inst-e{i}.org")
        _setup(db, u, f"Extra{i}", "faculty", checked=True)
        _volunteer(client, u)
    view = _ask(client, world)
    for _ in range(12):
        waiting = db.query(Offer).filter_by(request_id=view["id"], status="pending").all()
        assert len(waiting) <= 3
        if not waiting:
            break
        off = waiting[0]
        client.post(f"{V}/offers/{off.id}/respond", json={"accept": False}, headers=auth(db.get(User, off.adviser_id)))
        db.expire_all()
    assert db.query(Offer).filter_by(request_id=view["id"]).count() == service.MAX_OFFERS


def test_ask_again_goes_to_new_people(client, world, db):
    cid, clean = _match(client, world)
    rid = db.get(Conversation, cid).request_id
    assert client.post(f"{V}/requests/{rid}/again", headers=auth(world["req"])).status_code == 409  # still talking
    client.post(f"{V}/conversations/{cid}/close", headers=auth(clean))
    r = client.post(f"{V}/requests/{rid}/again", headers=auth(world["req"]))
    assert r.status_code == 201 and r.json()["situation"] == SITUATION
    assert _offered(client, world) == set()  # the named people still count, and clean is not asked twice


def test_close_with_avoid_never_matches_the_pair_again_and_stores_no_ids(client, world, db):
    from agora.modules.outsideear.models import Avoid

    cid, clean = _match(client, world)
    client.post(f"{V}/conversations/{cid}/close", json={"avoid": True}, headers=auth(clean))
    [row] = db.query(Avoid).all()
    assert clean.id not in row.pair_tag and world["req"].id not in row.pair_tag
    _ask(client, world)
    assert _offered(client, world) == set()


def test_no_topic_overlap_still_reaches_someone(client, world):
    _post(client, world, topics="something quite different", named_parties=["boss@uni-boss.edu"])
    assert _offered(client, world) == {"clean"}


def test_an_adviser_without_a_pen_name_or_paused_gets_nothing(client, world, db):
    clean = world["adv"]["clean"]
    db.query(Persona).filter_by(user_id=clean.id).one().enabled = False
    db.commit()
    _ask(client, world)
    assert _offered(client, world) == set()


def test_pausing_and_leaving_hand_the_questions_on(client, world, db):
    clean = world["adv"]["clean"]
    view = _ask(client, world)
    _volunteer(client, clean, active=False)
    assert client.get(f"{V}/offers", headers=auth(clean)).json() == []
    db.expire_all()
    assert db.get(EarRequest, view["id"]).status == "no_match"
    assert client.delete(f"{V}/adviser", headers=auth(clean)).status_code == 204
    assert client.get(f"{V}/adviser/me", headers=auth(clean)).status_code == 404
    assert db.query(Adviser).filter_by(user_id=clean.id).count() == 0


def test_timing_window_of_zero_is_now():
    assert abs(timing.later((0, 0)) - datetime.now(UTC)) < timedelta(seconds=5)
