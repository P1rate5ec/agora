"""The notice "new people fit your work" (newfit.py): off by default, the member's own choice, once a week at most, never
about one or two people, exactly Discover's people and rules, a place and never a number, no names outside the app."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core.ids import utcnow
from agora.modules.matching import api, newfit, parts, service
from agora.modules.matching.fingerprint import get_fingerprint
from agora.modules.matching.models import Exposure, NewFit
from agora.modules.notifications import emailer, mail, notices
from agora.modules.notifications import service as notify_service
from agora.modules.notifications.models import NotificationItem, PushOutbox
from tests.conftest import auth
from tests.matching.fixtures import BIOLOGIST, ECONOMIST, PHYSICIST

WEEK = timedelta(days=7, minutes=1)


@pytest.fixture(params=["classic", "network"])
def on(request, monkeypatch):
    monkeypatch.setenv(newfit.NEW_FIT_ENV, "on")
    monkeypatch.setenv("AGORA_MATCHING_RANKER", request.param)
    return request.param


@pytest.fixture
def town(on, db, make_user, world):
    """Ana (who wants the notice since a week ago) and fourteen economists who were here before her."""
    t0 = utcnow() - WEEK

    def join(name, profile, ready=None, **kw):
        n = kw.pop("orcid_n", len(world.profiles) + 1)
        u = make_user(name, orcid=f"0000-0003-0000-{n:04d}", **kw)
        world.profiles[u.id] = dict(profile)
        api.refresh_fingerprint(db, u.id)
        get_fingerprint(db, u.id).ready_at = ready or utcnow() - timedelta(days=1)
        db.commit()
        return u

    ana = join("Ana", PHYSICIST, t0)
    for i in range(14):
        join(f"Eco{i}", ECONOMIST, t0 - timedelta(days=30))
    newfit.save(db, ana.id, True, now=t0)
    db.commit()
    return ana, join


def _items(db, user):
    return db.scalars(select(NotificationItem).where(NotificationItem.user_id == user.id,
                                                     NotificationItem.kind == newfit.KIND)).all()


def _run(db, **later):
    out = newfit.run(db, now=utcnow() + timedelta(**later))
    db.commit()
    return out


# ---- the switch and the choice ---------------------------------------------------------------

def test_off_by_default(db, client, make_user, world, monkeypatch):
    monkeypatch.delenv(newfit.NEW_FIT_ENV, raising=False)
    u = make_user("Ana")
    assert client.get("/v1/matching/new-fit", headers=auth(u)).json() == {"enabled": False}
    assert client.put("/v1/matching/new-fit", headers=auth(u), json={"wanted": True}).status_code == 404
    db.add(NewFit(user_id=u.id, wanted=True, since=utcnow() - WEEK, looked_at=utcnow() - WEEK))
    db.commit()
    assert newfit.run(db) == {"looked": 0, "told": 0}
    assert any(name == "matching.new_fit" for name, _f, _i in api.PERIODIC_JOBS)


def test_starts_off_for_each_member_and_is_theirs_to_choose(client, make_user, world, on):
    u = make_user("Ana")
    assert client.get("/v1/matching/new-fit", headers=auth(u)).json() == {"enabled": True, "wanted": False}
    assert client.put("/v1/matching/new-fit", headers=auth(u), json={"wanted": True}).json()["wanted"] is True
    assert client.get("/v1/matching/new-fit", headers=auth(u)).json()["wanted"] is True
    assert client.put("/v1/matching/new-fit", headers=auth(u), json={"wanted": False}).json()["wanted"] is False


# ---- who counts ------------------------------------------------------------------------------

def test_three_new_strong_fits_are_told_as_a_number_only(db, town, on):
    ana, join = town
    new = [join(f"Newcomer{i}", BIOLOGIST) for i in range(3)]
    assert _run(db) == {"looked": 1, "told": 1}
    (item,) = _items(db, ana)
    assert item.title == "3 new people fit your work" and item.data == {"count": 3}
    said = json.dumps([item.title, item.body, item.data, db.scalars(select(PushOutbox)).one().message])
    assert not any(u.id in said or u.display_name in said for u in new)
    # They are the people Discover shows her, and looking for them counted as no exposure.
    assert {u.id for u in new} <= {c["user_id"] for c in service.suggestions(db, ana.id)}


@pytest.mark.parametrize("n", [1, 2])
def test_one_or_two_are_never_mentioned_and_count_later(db, town, on, n):
    ana, join = town
    for i in range(n):
        join(f"First{i}", BIOLOGIST)
    assert _run(db)["told"] == 0 and _items(db, ana) == []
    row = db.scalar(select(NewFit).where(NewFit.user_id == ana.id))
    assert row.notified_at is None
    for i in range(3 - n):
        join(f"Later{i}", BIOLOGIST)
    assert _run(db, hours=2) == {"looked": 0, "told": 0}, "the third arrival must not set off a notice at once"
    assert _run(db, days=7, hours=1)["told"] == 1
    assert _items(db, ana)[0].data == {"count": 3}


def test_at_most_one_a_week_and_nobody_is_new_twice(db, town, on):
    ana, join = town
    for i in range(3):
        join(f"A{i}", BIOLOGIST)
    assert _run(db)["told"] == 1
    assert _run(db, days=7, hours=1)["told"] == 0, "nobody joined since"
    for uid in newfit.strong(db, ana.id):  # out of the way: the places are few and the A's fit just as well as the B's
        service.skip(db, ana.id, uid)
    for i in range(3):
        join(f"B{i}", BIOLOGIST, utcnow() + timedelta(hours=1))
    newfit.save(db, ana.id, False)
    newfit.save(db, ana.id, True)
    assert _run(db, days=1)["told"] == 0
    db.scalar(select(NewFit).where(NewFit.user_id == ana.id)).since = utcnow()
    assert _run(db, days=7, hours=1)["told"] == 1
    assert [i.data["count"] for i in _items(db, ana)] == [3, 3]
    assert _run(db, days=15)["told"] == 0


def test_new_people_who_do_not_fit_are_not_news(db, town, on):
    _ana, join = town
    for i in range(5):
        join(f"NewEco{i}", {**ECONOMIST, "bio": "Wages and minimum income panels."})
    for i in range(2):
        join(f"Fit{i}", BIOLOGIST)
    assert _run(db) == {"looked": 1, "told": 0}


def test_strong_is_a_place_in_the_list_not_a_number(db, town, on):
    ana, join = town
    twins = [join(f"Twin{i}", PHYSICIST) for i in range(6)]
    # 20 people can be ordered for her: the best quarter is five, although all six twins have the same similarity.
    assert len(newfit.strong(db, ana.id)) == 5 and newfit.strong(db, ana.id) < {t.id for t in twins}


def test_a_tiny_pool_has_no_strong_fits(db, make_user, world, on):
    people = []
    for i, prof in enumerate([PHYSICIST, *[BIOLOGIST] * 3]):
        u = make_user(f"P{i}")
        world.profiles[u.id] = dict(prof)
        api.refresh_fingerprint(db, u.id)
        people.append(u)
    assert len(service.suggestions(db, people[0].id)) == 3 and newfit.strong(db, people[0].id) == set()


@pytest.mark.parametrize("why", ["block", "blocked_by", "connected", "pending", "skipped", "saved", "held", "banned",
                                 "hidden", "language"])
def test_discovers_own_rules_decide(db, town, world, on, monkeypatch, why):
    """Four new fits; two of them fall to one of Discover's rules, so too few are left to say anything."""
    ana, join = town
    new = [join(f"N{i}", BIOLOGIST) for i in range(4)]
    for u in new[:2]:
        if why == "block":
            world.block(ana.id, u.id)
        elif why == "blocked_by":
            world.block(u.id, ana.id)
        elif why == "connected":
            world.connect(ana.id, u.id)
        elif why == "pending":
            world.pending.add((u.id, ana.id))
        elif why == "skipped":
            service.skip(db, ana.id, u.id)
        elif why == "saved":
            service.save(db, ana.id, u.id)
        elif why == "held":
            u.status = "pending"
        elif why == "banned":
            u.status = "banned"
        elif why == "hidden":
            from agora.modules.matching import deps

            monkeypatch.setattr(deps, "hidden_from_matching", lambda _db, uid: uid in {x.id for x in new[:2]})
            api.refresh_fingerprint(db, u.id)
        else:
            world.profiles[u.id]["languages"] = ["fi"]
            api.refresh_fingerprint(db, u.id)
    db.commit()
    assert newfit.strong(db, ana.id).isdisjoint({u.id for u in new[:2]})
    assert _run(db) == {"looked": 1, "told": 0}


def test_whoever_was_there_when_she_opened_discover_is_not_news(db, client, town, on):
    ana, join = town
    for i in range(3):
        join(f"N{i}", BIOLOGIST)
    assert client.get("/v1/matching/suggestions", headers=auth(ana)).status_code == 200
    db.expire_all()
    assert _run(db) == {"looked": 1, "told": 0}


def test_nobody_stays_new_for_ever(db, town, on):
    ana, join = town
    db.scalar(select(NewFit).where(NewFit.user_id == ana.id)).since = utcnow() - timedelta(days=200)
    for i in range(3):
        join(f"Old{i}", BIOLOGIST, utcnow() - newfit.NEW_FOR - timedelta(days=1))
    assert _run(db)["told"] == 0


# ---- when somebody becomes new ---------------------------------------------------------------

def test_ready_is_set_once_when_there_is_enough_to_match_on(db, make_user, world):
    u = make_user("Ana")
    world.profiles[u.id] = {"fields": ["Physics"], "bio": ""}
    api.refresh_fingerprint(db, u.id)
    assert get_fingerprint(db, u.id).ready_at is None  # a field alone: not yet
    world.profiles[u.id] = dict(PHYSICIST)
    api.refresh_fingerprint(db, u.id)
    first = get_fingerprint(db, u.id).ready_at
    assert first is not None
    world.profiles[u.id]["methods"] = ["x-ray diffraction"]
    api.refresh_fingerprint(db, u.id)
    assert get_fingerprint(db, u.id).ready_at == first  # an edit does not make anyone new again


def test_enough_needs_to_say_what_they_work_on():
    assert not parts.substantial({"bio", "methods", "open_questions"})
    assert not parts.substantial({"fields", "bio"})
    assert parts.substantial({"fields", "topics", "methods"}) and parts.substantial({"works", "bio", "methods"})


# ---- notification settings -------------------------------------------------------------------

def test_a_pause_keeps_the_look_for_later(db, town, on):
    ana, join = town
    for i in range(3):
        join(f"N{i}", BIOLOGIST)
    notify_service.set_pause(db, ana.id, "24h")
    assert _run(db) == {"looked": 0, "told": 0}
    assert _run(db, hours=25)["told"] == 1


def test_all_channels_off_means_no_look(db, town, on):
    ana, join = town
    for i in range(3):
        join(f"N{i}", BIOLOGIST)
    notify_service.update_prefs(db, ana.id, kinds={"matching": {"in_app": False, "push": False, "email": False}})
    assert _run(db) == {"looked": 0, "told": 0}


def test_a_held_member_is_told_nothing(db, town, on):
    ana, join = town
    for i in range(3):
        join(f"N{i}", BIOLOGIST)
    ana.status = "pending"
    db.commit()
    assert _run(db) == {"looked": 0, "told": 0}


def test_quiet_hours_hold_the_push(db, town, on):
    ana, join = town
    for i in range(3):
        join(f"N{i}", BIOLOGIST)
    now = utcnow()
    notify_service.update_prefs(db, ana.id, quiet_start=(now - timedelta(hours=1)).strftime("%H:%M"),
                                quiet_end=(now + timedelta(hours=2)).strftime("%H:%M"), timezone_name="UTC")
    assert _run(db)["told"] == 1
    row = db.scalars(select(PushOutbox)).one()
    assert mail.aware(row.next_attempt_at) > now + timedelta(hours=1)


@pytest.fixture
def outbox(monkeypatch):
    monkeypatch.setenv("AGORA_NOTIFY_EMAIL_DEFAULT", "on")
    f = emailer.FakeEmailSender()
    emailer.set_email_sender(f)
    yield f
    emailer.set_email_sender(None)


def _mails(db):
    db.commit()
    mail.process_email_outbox(db, now=utcnow() + notices.HOLD + timedelta(minutes=1))
    db.commit()


@pytest.mark.parametrize("lang,line,subject", [
    ("en", "3 new people fit your work.", "New people on Agora fit your work"),
    ("fr", "3 nouvelles personnes correspondent à vos travaux.", "De nouvelles personnes sur Agora correspondent à vos travaux"),
])
def test_the_mail_has_a_number_and_no_name_in_the_members_language(db, town, on, outbox, lang, line, subject):
    ana, join = town
    notify_service.update_prefs(db, ana.id, language=lang)
    new = [join(f"Newcomer{i}", BIOLOGIST) for i in range(3)]
    assert _run(db)["told"] == 1
    _mails(db)
    (m,) = outbox.sent
    assert m.to == ana.email and m.subject == subject and line in m.text
    assert not any(u.display_name in m.text or u.id in m.text for u in new)
    assert _items(db, ana)[0].title == newfit.TITLE[lang].format(n=3)


def test_mail_only_says_it_without_a_number(db, town, on, outbox):
    ana, join = town
    notify_service.update_prefs(db, ana.id, language="en", kinds={newfit.KIND: {"in_app": False, "push": False}})
    for i in range(3):
        join(f"N{i}", BIOLOGIST)
    assert _run(db)["told"] == 1
    _mails(db)
    assert "- New people fit your work." in outbox.sent[0].text


def test_turning_it_off_stops_what_is_queued(db, town, on, outbox):
    ana, join = town
    for i in range(3):
        join(f"N{i}", BIOLOGIST)
    assert _run(db)["told"] == 1
    newfit.save(db, ana.id, False)
    _mails(db)
    notify_service.process_outbox(db, now=utcnow() + timedelta(minutes=1))
    assert outbox.sent == [] and db.scalars(select(PushOutbox)).one().status == "dropped"


# ---- housekeeping ----------------------------------------------------------------------------

def test_one_members_error_does_not_stop_the_others(db, town, on, monkeypatch):
    ana, join = town
    ben = join("Ben", PHYSICIST, utcnow() - WEEK)
    newfit.save(db, ben.id, True, now=utcnow() - WEEK - timedelta(hours=1))
    for i in range(4):
        join(f"N{i}", BIOLOGIST)
    real = newfit.strong
    monkeypatch.setattr(newfit, "strong", lambda d, uid: 1 / 0 if uid == ben.id else real(d, uid))
    assert _run(db) == {"looked": 2, "told": 1}
    assert len(_items(db, ana)) == 1 and _items(db, ben) == []


def test_a_run_stops_when_its_time_is_up_and_the_next_one_goes_on(db, make_user, world, on, monkeypatch):
    now = utcnow()
    for i in range(3):  # user i has waited longest
        db.add(NewFit(user_id=make_user(f"w{i}").id, wanted=True, since=now, looked_at=now - timedelta(days=20 - i)))
    db.flush()
    seen: list[str] = []
    clock = iter(range(100))
    monkeypatch.setattr(newfit.time, "monotonic", lambda: next(clock))  # one second per member
    monkeypatch.setattr(newfit, "RUN_SECONDS", 3)
    real = newfit.look
    monkeypatch.setattr(newfit, "look", lambda db_, uid, *a: seen.append(uid) or real(db_, uid, *a))
    order = [r.user_id for r in db.execute(select(NewFit).order_by(NewFit.looked_at)).scalars()]
    assert newfit.run(db, now=now)["looked"] == 2
    assert newfit.run(db, now=now)["looked"] == 1
    assert seen == order


def test_looking_counts_as_no_exposure(db, town, on, monkeypatch):
    monkeypatch.setenv("AGORA_MATCHING_EXPOSURE_CAP", "20")
    _ana, join = town
    for i in range(3):
        join(f"N{i}", BIOLOGIST)
    assert _run(db)["told"] == 1
    assert db.scalars(select(Exposure)).all() == []


def test_export_and_deletion(db, town, on):
    ana, _ = town
    out = api.export_user_data(db, ana.id)
    assert out["new_fit_notice"]["wanted"] is True and out["profile_ready_since"]
    api.delete_user_data(db, ana.id)
    assert db.scalar(select(NewFit).where(NewFit.user_id == ana.id)) is None
