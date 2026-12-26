"""The worker job and the introduction: who may be proposed, what each side sees at every step."""
from datetime import timedelta

import pytest

from agora.core.groups import add_member
from agora.core.ids import utcnow
from agora.core.models import Group
from agora.modules.anomaly import api, service
from agora.modules.anomaly import matches as mt
from agora.modules.anomaly.models import AnomalyEntry, AnomalyMatch
from agora.modules.moderation import service as moderation
from tests.conftest import auth

from .helpers import BASE, REWORDED, answer, days_pass, log, matches, pair, run_job, share

QUIET = {"match_id", "my_entry_id", "my_entry_label", "my_consent", "my_name_shared", "status", "same", "message", "created_on", "ends_on"}


def introduce(client, db, a, b):
    mid = pair(client, db, a, b)
    answer(client, a, mid)
    assert answer(client, b, mid).json()["status"] == "introduced"
    return mid


# ---- when somebody is told ----------------------------------------------------------------------------------------

def test_nobody_is_told_at_once(client, db, make_user, notes):
    a, b = make_user(), make_user()
    assert log(client, a).json().keys() == log(client, b, **REWORDED).json().keys()
    assert run_job(db) == 0 and run_job(db, utcnow() + timedelta(days=service.WAIT_DAYS - 1)) == 0
    assert notes == [] and matches(client, a) == []
    days_pass(db)
    assert run_job(db) == 1 and sorted(n[0] for n in notes) == sorted([a.id, b.id])


def test_the_wait_is_random_within_its_bounds(client, db, make_user):
    for _ in range(4):
        log(client, make_user())
    waits = {(service.aware(e.match_after) - utcnow()) for e in db.query(AnomalyEntry)}
    assert len(waits) == 4
    assert all(timedelta(days=2.9) < w <= timedelta(days=service.WAIT_DAYS + service.WAIT_SPREAD_DAYS) for w in waits)


def test_new_accounts_are_not_matched(client, db, make_user, notes):
    a, b = make_user(), make_user()
    log(client, a)
    log(client, b, **REWORDED)
    days_pass(db)
    b.created_at = utcnow() - timedelta(days=mt.ACCOUNT_DAYS - 1)
    db.commit()
    assert run_job(db) == 0 and notes == []


def test_the_notice_says_nothing_about_the_entry(client, db, make_user, notes):
    a, b = make_user("Alice"), make_user("Bob")
    mid = pair(client, db, a, b)
    for _uid, kind, title, body, data in notes:
        assert kind == "anomaly.match" and "similar anomaly" in title and data.keys() == {"match_id", "entry_id"}
        assert not any(w in title + body for w in ("HEK", "Alice", "Bob"))
    m = client.get(f"/v1/anomaly/matches/{mid}", headers=auth(a)).json()
    assert m.keys() == QUIET and {"system", "quantity", "direction"} <= set(m["same"])
    assert client.get(f"/v1/anomaly/matches/{mid}", headers=auth(make_user())).status_code == 404


def test_cooldown_and_no_second_proposal_of_the_same_two(client, db, make_user, notes):
    a, b, c = make_user(), make_user(), make_user()
    pair(client, db, a, b)
    log(client, c)
    days_pass(db)
    assert run_job(db) == 0  # a and b were matched just now
    later = utcnow() + timedelta(days=mt.COOLDOWN_DAYS + 1)
    assert run_job(db, later) == 1
    assert {frozenset((m.user_a, m.user_b)) for m in db.query(AnomalyMatch)} > {frozenset((a.id, b.id))}
    assert run_job(db, later + timedelta(days=mt.COOLDOWN_DAYS + 1)) == 1  # c with the one that is left
    assert run_job(db, later + timedelta(days=400)) == 0


def test_someone_who_never_says_yes_gets_no_more_matches(client, db, make_user, notes):
    a = make_user()
    for i in range(mt.MAX_NOT_YES + 1):
        other = make_user()
        log(client, other, **REWORDED)
        if not i:
            log(client, a)
        days_pass(db)
        now = utcnow() + timedelta(days=i * (mt.COOLDOWN_DAYS + 1))
        # each round only `a` and the newcomer are free: the earlier ones have been proposed to `a` already
        for m in db.query(AnomalyMatch).filter(AnomalyMatch.user_a != a.id, AnomalyMatch.user_b != a.id):
            db.delete(m)
        db.query(AnomalyEntry).filter(AnomalyEntry.creator_id.notin_([a.id, other.id])).update({"seek_match": False})
        db.commit()
        assert run_job(db, now) == (1 if i < mt.MAX_NOT_YES else 0)


@pytest.mark.parametrize("why", ["connected", "group", "coauthor", "blocked", "banned", "not looking"])
def test_who_is_never_proposed(client, db, make_user, notes, monkeypatch, why):
    from agora.modules.integrations import api as integrations
    from agora.modules.requests import api as requests

    a, b = make_user(), make_user()
    log(client, a)
    log(client, b, **REWORDED, seek_match=why != "not looking")
    days_pass(db)
    if why == "connected":
        monkeypatch.setattr(requests, "are_connected", lambda *_a: True)
    elif why == "coauthor":
        monkeypatch.setattr(integrations, "coauthor_keys", lambda *_a: {"orcid:1"})
    elif why == "blocked":
        moderation.block(db, b.id, a.id)
    elif why == "banned":
        b.status = "banned"
    elif why == "group":
        g = Group(name="g", created_by=a.id)
        db.add(g)
        db.flush()
        add_member(db, g.id, a.id, "admin")
        add_member(db, g.id, b.id)
    db.commit()
    assert run_job(db) == 0 and notes == []


def test_a_failing_safety_check_introduces_nobody(client, db, make_user, notes, monkeypatch):
    from agora.modules.moderation import api as mod

    a, b = make_user(), make_user()
    log(client, a)
    log(client, b, **REWORDED)
    days_pass(db)

    def boom(*_a):
        raise RuntimeError("down")

    monkeypatch.setattr(mod, "may_reach", boom)
    assert run_job(db) == 0 and notes == []


def test_opposite_results_are_never_proposed(client, db, make_user, notes):
    log(client, make_user())
    log(client, make_user(), direction="down")
    days_pass(db)
    assert run_job(db) == 0


# ---- saying no, blocking, leaving: the other side cannot tell -----------------------------------------------------

@pytest.mark.parametrize("what", ["no", "block", "delete", "edit", "stop looking"])
def test_the_other_side_cannot_tell_what_happened(client, db, make_user, notes, what):
    a, b = make_user(), make_user()
    mid = pair(client, db, a, b)
    entry = matches(client, a)[0]["my_entry_id"]
    before = matches(client, b)[0]
    if what == "no":
        assert answer(client, a, mid, False).json()["status"] == "declined"
    elif what == "block":
        moderation.block(db, a.id, b.id)
        db.commit()
    elif what == "delete":
        client.delete(f"/v1/anomaly/entries/{entry}", headers=auth(a))
        assert matches(client, a) == []
    else:
        client.patch(f"/v1/anomaly/entries/{entry}", headers=auth(a),
                     json={"seek_match": False} if what == "stop looking" else {"system": "HEK293 clone B2"})
        assert answer(client, a, mid).status_code == 410
    assert matches(client, b)[0] == before and len(notes) == 2
    assert answer(client, b, mid).json() == {**before, "my_consent": True}
    if what == "block":  # and the one who blocked learns nothing from saying yes afterwards
        assert answer(client, a, mid).json()["status"] == "pending"
    run_job(db)
    assert matches(client, b)[0]["status"] == "pending" and len(notes) == 2


def test_a_no_can_become_a_yes(client, db, make_user, notes):
    a, b = make_user(), make_user()
    mid = pair(client, db, a, b)
    answer(client, a, mid, False)
    answer(client, b, mid)
    assert answer(client, a, mid).json()["status"] == "introduced"


def test_a_block_that_is_lifted_lets_the_match_go_on(client, db, make_user, notes):
    a, b = make_user(), make_user()
    mid = pair(client, db, a, b)
    moderation.block(db, a.id, b.id)
    db.commit()
    answer(client, a, mid)
    answer(client, b, mid)
    moderation.unblock(db, a.id, b.id)
    db.commit()
    run_job(db)
    assert matches(client, a)[0]["status"] == "introduced"


def test_unanswered_matches_run_out_for_both(client, db, make_user, notes, monkeypatch):
    a, b = make_user(), make_user()
    mid = pair(client, db, a, b)
    late = utcnow() + timedelta(days=mt.MATCH_TTL_DAYS + 1)
    monkeypatch.setattr(mt, "utcnow", lambda: late)
    assert matches(client, a)[0]["status"] == "closed" and answer(client, b, mid).status_code == 410
    run_job(db, late)
    assert db.query(AnomalyMatch).one().status == "closed"


# ---- the two steps ------------------------------------------------------------------------------------------------

def test_pen_names_first_real_names_only_when_both_ask(client, db, make_user, notes):
    from agora.modules.profile import persona

    a, b = make_user("Alice Real"), make_user("Bob Real")
    persona.set_persona(db, b.id, persona.PersonaIn(pen_name="Quiet Heron", enabled=True, show_badges=[]))
    db.commit()
    seen = []
    mid = pair(client, db, a, b)
    assert share(client, a, mid).status_code == 409
    seen.append(answer(client, a, mid).text)
    seen.append(answer(client, b, mid).text)
    assert client.get(f"/v1/anomaly/matches/{mid}", headers=auth(a)).json()["introduction"]["persona"]["pen_name"] == "Quiet Heron"
    first = share(client, a, mid)
    assert first.json()["my_name_shared"] is True and "person" not in first.json()
    seen += [first.text, client.get("/v1/anomaly/matches", headers=auth(a)).text, client.get("/v1/anomaly/matches", headers=auth(b)).text]
    assert '"my_name_shared":true' not in seen[-1]  # b is not told that a pressed the button
    seen += [str(n[1:]) for n in notes]
    for t in seen:
        assert not any(w in t for w in (a.id, b.id, "Alice", "Bob"))
    done = share(client, b, mid).json()
    assert done["status"] == "connected" and done["person"] == {"user_id": a.id, "display_name": "Alice Real", "request": "pending"}
    assert matches(client, a)[0]["person"]["display_name"] == "Bob Real"
    from agora.modules.requests import api as requests

    assert requests.has_pending(db, a.id, b.id)


def test_a_shared_name_can_be_taken_back(client, db, make_user, notes):
    a, b = make_user(), make_user()
    mid = introduce(client, db, a, b)
    share(client, a, mid)
    assert share(client, a, mid, False).json()["my_name_shared"] is False
    assert share(client, b, mid).json()["status"] == "introduced"


def test_a_block_after_the_introduction_stops_the_names_without_a_sign(client, db, make_user, notes):
    a, b = make_user(), make_user()
    mid = introduce(client, db, a, b)
    before = matches(client, a)[0]
    share(client, b, mid)
    moderation.block(db, a.id, b.id)
    db.commit()
    assert matches(client, a)[0] == before  # whether the suspect is the person behind the pen name stays open
    assert share(client, a, mid).json() == {**before, "my_name_shared": True}


def test_a_block_after_the_names_hides_them(client, db, make_user, notes):
    a, b = make_user("Alice"), make_user("Bob")
    mid = introduce(client, db, a, b)
    share(client, a, mid)
    share(client, b, mid)
    moderation.block(db, a.id, b.id)
    db.commit()
    r = client.get(f"/v1/anomaly/matches/{mid}", headers=auth(b))
    assert r.json()["status"] == "closed" and "Alice" not in r.text


def test_names_are_shared_even_when_the_request_cannot_be_sent(client, db, make_user, notes, monkeypatch):
    from fastapi import HTTPException

    from agora.modules.requests import api as requests

    def full(*_a, **_k):
        raise HTTPException(status_code=429, detail="daily connect request limit reached")

    monkeypatch.setattr(requests, "create_request", full)
    a, b = make_user(), make_user()
    mid = introduce(client, db, a, b)
    share(client, a, mid)
    done = share(client, b, mid)
    assert done.status_code == 200 and done.json()["person"]["request"] == "none"


def test_ending_and_reporting(client, db, make_user, notes):
    from agora.modules.moderation.models import Report

    a, b = make_user(), make_user()
    mid = pair(client, db, a, b)
    url = f"/v1/anomaly/matches/{mid}"
    assert client.post(f"{url}/report", json={"reason": "other"}, headers=auth(a)).status_code == 409  # nothing seen yet
    answer(client, a, mid)
    answer(client, b, mid)
    r = client.post(f"{url}/report", json={"reason": "harassment", "details": "rude pen name"}, headers=auth(a))
    assert r.status_code == 200 and b.id not in r.text
    rep = db.query(Report).one()
    assert rep.target_user_id == b.id and rep.reporter_id is None
    assert client.post(f"{url}/end", headers=auth(a)).json()["status"] == "closed"
    assert matches(client, b)[0]["status"] == "closed" and "introduction" not in matches(client, b)[0]


def test_only_staff_can_start_the_job(client, make_user):
    assert client.post("/v1/anomaly/jobs/find-matches", headers=auth(make_user())).status_code == 403


def test_export_holds_only_what_the_member_may_see(client, db, make_user, notes):
    a, b = make_user("Alice"), make_user("Bob")
    pair(client, db, a, b)
    text = str(api.export_user_data(db, a.id))
    assert BASE["observed"] in text and REWORDED["observed"] not in text and b.id not in text and "Bob" not in text
