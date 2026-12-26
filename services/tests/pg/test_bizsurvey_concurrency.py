"""Postgres races: intro quota, brief and hand limits, response cap, one answer each, one charge."""
from __future__ import annotations

import os
import threading
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from agora.core import db as core_db
from agora.core.ids import utcnow
from agora.modules.business import briefs, intros, outreach, service
from agora.modules.business.models import BusinessBrief, BusinessInterest, BusinessIntro, BusinessSeat
from agora.modules.business.plans import PLANS
from agora.modules.surveys import service as surveys
from agora.modules.surveys import taking
from agora.modules.surveys.models import Survey, SurveyResponse, SurveyStart

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
N = 6


def _race(work) -> list:
    barrier, out, lock = threading.Barrier(N), [None] * N, threading.Lock()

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
            out[i] = res

    threads = [threading.Thread(target=run, args=(i,)) for i in range(N)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def _count(db, model, *where) -> int:
    db.expire_all()
    return db.scalar(select(func.count()).select_from(model).where(*where))


def _org(db, make_user, plan="startup_free"):
    owner = make_user("owner")
    org = service.create_org(db, owner.id, {"name": "Fold Labs", "kind": "startup"})
    org.plan = plan
    db.commit()
    return owner.id, org.id, org.slug


BRIEF = {"category": "beta_testing", "title": "Test our tool", "body": "x" * 30, "fields": [], "compensation": "",
         "remote": True}


def test_intro_quota_holds_under_a_race(db, make_user, monkeypatch):
    owner, org_id, slug = _org(db, make_user, "startup_plus")
    targets = []
    for i in range(N):
        u = make_user(f"m{i}")
        outreach.set_optin(db, u.id, ["beta_testing"])
        targets.append(u.id)
    db.commit()
    monkeypatch.setitem(PLANS["startup_plus"], "contacts_per_month", 2)
    out = _race(lambda s, i: intros.send(s, slug, owner, "beta_testing", "Would you try our tool this week?",
                                         user_id=targets[i]))
    assert sum(isinstance(r, BusinessIntro) for r in out) == 2
    assert _count(db, BusinessIntro, BusinessIntro.org_id == org_id) == 2


def test_open_brief_limit_holds_under_a_race(db, make_user):
    owner, org_id, _slug = _org(db, make_user)
    _race(lambda s, i: briefs.create(s, service.get_org(s, org_id), owner, dict(BRIEF)).id)
    assert _count(db, BusinessBrief, BusinessBrief.org_id == org_id) == 1


def test_one_hand_each_under_a_race(db, make_user):
    owner, org_id, _slug = _org(db, make_user)
    bid = briefs.create(db, service.get_org(db, org_id), owner, dict(BRIEF)).id
    member = make_user("m").id
    db.commit()
    _race(lambda s, i: outreach.raise_hand(s, bid, member, "").id)
    assert _count(db, BusinessInterest, BusinessInterest.brief_id == bid) == 1


def test_owned_organisation_limit_holds_under_a_race(db, make_user):
    owner = make_user("o").id
    db.commit()
    _race(lambda s, i: service.create_org(s, owner, {"name": f"Lab number {i}", "kind": "startup"}).id)
    assert _count(db, BusinessSeat, BusinessSeat.user_id == owner) == 3


def _survey(db, owner_id: str, **extra) -> str:
    s = surveys.create(db, owner_id, {"title": "Notebooks", "questions": [
        {"type": "single", "text": "Do you?", "options": ["yes", "no"]}],
        "consent_text": "Anonymous answers for a study of notebooks; withdraw before close.", **extra})
    db.commit()
    return s.id


def _respondents(db, make_user, sid: str, n: int) -> list[str]:
    survey = db.get(Survey, sid)
    ids = []
    for i in range(n):
        u = make_user(f"r{i}", created_at=utcnow() - timedelta(days=30))
        surveys.set_prefs(db, u.id, True, [])
        db.add(SurveyStart(survey_id=sid, respondent_tag=surveys.tag_for(survey, u.id, "start"),
                           started_at=utcnow() - timedelta(minutes=5)))
        ids.append(u.id)
    db.commit()
    return ids


def test_response_cap_and_numbering_hold_under_a_race(db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_SURVEYS_PRICE_MINOR", "0")
    owner = make_user("o").id
    sid = _survey(db, owner)
    surveys.publish(db, sid, owner)
    db.get(Survey, sid).max_responses = 3
    db.commit()
    people = _respondents(db, make_user, sid, N)
    _race(lambda s, i: taking.submit(s, sid, people[i], True, {"q1": "yes"}))
    db.expire_all()
    assert sorted(db.scalars(select(SurveyResponse.seq).where(SurveyResponse.survey_id == sid))) == [1, 2, 3]


def test_double_submit_records_one_answer(db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_SURVEYS_PRICE_MINOR", "0")
    owner = make_user("o").id
    sid = _survey(db, owner)
    surveys.publish(db, sid, owner)
    db.commit()
    [person] = _respondents(db, make_user, sid, 1)
    _race(lambda s, i: taking.submit(s, sid, person, True, {"q1": "yes"}))
    assert _count(db, SurveyResponse, SurveyResponse.survey_id == sid) == 1


def test_double_publish_charges_once(db, make_user):
    from agora.modules.payments import api as pay
    from agora.modules.payments.models import LedgerTransaction

    owner = make_user("o").id
    wallet = pay.get_or_create_wallet(db, "user", owner, "CAD")["wallet_id"]
    pay.credit_wallet(db, wallet, 2000, "top-up", "t:1")
    sid = _survey(db, owner)
    before = _count(db, LedgerTransaction)
    out = _race(lambda s, i: surveys.publish(s, sid, owner))
    assert sum(isinstance(r, dict) for r in out) == 1, out
    assert _count(db, LedgerTransaction) == before + 1
    assert pay.wallet_balance(db, wallet) == 1500
