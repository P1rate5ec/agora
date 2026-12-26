"""Postgres races: the last seat, a link used while it is cancelled, answers arriving together, simultaneous reports."""
from __future__ import annotations

import os

import pytest
from sqlalchemy import select

from agora.core import groups
from agora.modules.business import team
from agora.modules.business.models import BusinessSeat
from agora.modules.surveys import service as surveys
from agora.modules.surveys import taking
from agora.modules.surveys.models import SurveyResponse
from agora.modules.tickles import moderate
from agora.modules.tickles import service as tickles
from agora.modules.tickles.models import TickleReport
from tests.pg.test_bizsurvey_concurrency import N, _count, _org, _race, _respondents, _survey

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")


def _errors(out: list) -> set[str]:
    return {type(x).__name__ for x in out if isinstance(x, Exception)}


def test_one_link_lets_one_person_in(db, make_user):
    owner, org_id, slug = _org(db, make_user)
    _seat, code = team.invite_link(db, slug, owner)
    people = [make_user(f"p{i}").id for i in range(N)]
    db.commit()
    out = _race(lambda s, i: team.redeem(s, code, people[i]))
    assert _count(db, BusinessSeat, BusinessSeat.org_id == org_id, BusinessSeat.accepted.is_(True)) == 2
    assert sum(isinstance(x, dict) for x in out) == 1 and _errors(out) == {"NotFound"}


@pytest.mark.parametrize("attempt", range(5))
def test_using_a_link_while_its_maker_is_removed(db, make_user, attempt):
    """Either the person got in before the link was cancelled or not at all; never a deadlock."""
    owner, org_id, slug = _org(db, make_user, "startup_plus")
    admin, friend = make_user("admin").id, make_user("friend").id
    seat = BusinessSeat(org_id=org_id, user_id=admin, role="admin", accepted=True)
    db.add(seat)
    db.flush()
    _link, code = team.invite_link(db, slug, admin)
    seat_id = seat.id
    db.commit()
    out = _race(lambda s, i: team.redeem(s, code, friend) if i == 0 else team.remove(s, slug, owner, seat_id) if i == 1 else None)
    assert _errors(out) <= {"NotFound"}
    joined = _count(db, BusinessSeat, BusinessSeat.org_id == org_id, BusinessSeat.user_id == friend)
    assert joined == (0 if isinstance(out[0], Exception) else 1)
    assert _count(db, BusinessSeat, BusinessSeat.org_id == org_id, BusinessSeat.user_id == "") == 0


def test_answers_arriving_together_each_get_their_own_place(db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_SURVEYS_PRICE_MINOR", "0")
    owner = make_user("o").id
    sid = _survey(db, owner)
    surveys.publish(db, sid, owner)
    db.commit()
    people = _respondents(db, make_user, sid, N)
    out = _race(lambda s, i: taking.submit(s, sid, people[i], True, {"q1": "yes"}))
    assert not _errors(out)
    db.expire_all()
    assert sorted(db.scalars(select(SurveyResponse.seq).where(SurveyResponse.survey_id == sid))) == list(range(1, N + 1))


def test_reports_together_are_all_counted(db, make_user):
    author, *people = [make_user(f"m{i}").id for i in range(N + 1)]  # nobody reports their own
    g = groups.create_group(db, "Dreamers", author, people)
    t = tickles.create_tickle(db, author, g.id, "What if", "", "hypothetical", "private")
    tid = t.id
    db.commit()
    out = _race(lambda s, i: moderate.report(s, people[i], "tickle", tid, "spam", ""))
    assert not _errors(out), out
    db.expire_all()
    assert [r.reports for r in db.scalars(select(TickleReport))] == [N]
