"""No change in what an owner sees may isolate one person's answers."""
import json

import pytest
from sqlalchemy import select

from agora.core import groups as cg
from agora.core.events import publish
from agora.modules.surveys.models import SurveyResponse
from tests.conftest import auth
from tests.surveys.test_surveys import _answer, _backdate_start, _draft, _old, _opt_in


@pytest.fixture(autouse=True)
def free(monkeypatch):
    monkeypatch.setenv("AGORA_SURVEYS_PRICE_MINOR", "0")
    monkeypatch.setattr("agora.modules.surveys.taking.MAX_ANSWERS_PER_DAY", 1000)


def _live(client, make_user, **extra):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner, min_k=5, **extra)
    assert client.post(f"/v1/surveys/{sid}/publish", headers=auth(owner)).status_code == 200
    return owner, sid


def _people(client, db, make_user, sid, n, start=0, **answer):
    out = []
    for i in range(start, start + n):
        u = _old(make_user, f"p{i}")
        _opt_in(client, u)
        _answer(client, db, u, sid, scale=1 + i % 5, text=f"note {i}", **answer)
        out.append(u)
    return out


def _results(client, owner, sid):
    return client.get(f"/v1/surveys/{sid}/results", headers=auth(owner)).json()


def _texts(r):
    return sorted(next(q for q in r["questions"] if q["type"] == "text")["answers"]) if r["released"] else []


def _withdraw(client, sid, user):
    r = client.delete(f"/v1/surveys/{sid}/answers/mine", headers=auth(user))
    assert r.status_code == 200, r.text


def test_closing_adds_at_least_five_answers_at_once(client, db, make_user):
    owner, sid = _live(client, make_user)
    _people(client, db, make_user, sid, 11)
    live = _texts(_results(client, owner, sid))
    client.post(f"/v1/surveys/{sid}/close", headers=auth(owner))
    final = _texts(_results(client, owner, sid))
    assert len(live) == 5 and len(final) == 11 and set(live) < set(final)


@pytest.mark.parametrize("who", [0, 6, 13])
def test_withdrawal_never_isolates_one_answer(client, db, make_user, who):
    owner, sid = _live(client, make_user)
    people = _people(client, db, make_user, sid, 14)
    before = set(_texts(_results(client, owner, sid)))
    _withdraw(client, sid, people[who])
    after = set(_texts(_results(client, owner, sid)))
    assert len(before ^ after) == 0 or len(before ^ after) >= 5
    client.post(f"/v1/surveys/{sid}/close", headers=auth(owner))
    final = set(_texts(_results(client, owner, sid)))
    assert f"note {who}" not in final
    for seen in (before, after):
        assert len(seen ^ final) == 0 or len(seen ^ final) >= 5


def test_early_withdrawal_loses_nothing_else(client, db, make_user):
    owner, sid = _live(client, make_user)
    people = _people(client, db, make_user, sid, 7)
    _withdraw(client, sid, people[2])  # nothing was ever shown: the newest answer takes its place
    client.post(f"/v1/surveys/{sid}/close", headers=auth(owner))
    assert _results(client, owner, sid)["responses"] == 6


def test_account_deletion_after_close_hides_the_whole_cohort_and_export_too(client, db, make_user):
    owner, sid = _live(client, make_user, raw_export=True)
    people = _people(client, db, make_user, sid, 12)
    client.post(f"/v1/surveys/{sid}/close", headers=auth(owner))
    before = _results(client, owner, sid)
    publish(db, "user.deleted", {"user_id": people[1].id})
    db.commit()
    after = _results(client, owner, sid)
    assert before["responses"] == 12 and after["responses"] in (5, 7) and after["left_out"] is True
    rows = client.get(f"/v1/surveys/{sid}/export", headers=auth(owner)).json()["rows"]
    assert len(rows) == after["responses"] and all(r["q4"] != "note 1" for r in rows)
    left = int(rows[0]["q4"].split()[1])  # somebody from the other group (places are random)
    publish(db, "user.deleted", {"user_id": people[left].id})
    db.commit()
    assert _results(client, owner, sid)["released"] is False
    assert client.get(f"/v1/surveys/{sid}/export", headers=auth(owner)).status_code == 409


def test_subtraction_and_averages_cannot_recover_small_cells(client, db, make_user):
    owner, sid = _live(client, make_user)
    for i in range(12):
        u = _old(make_user, f"p{i}")
        _opt_in(client, u)
        _answer(client, db, u, sid, scale=1 if i == 0 else 4 if i < 7 else 5)
    client.post(f"/v1/surveys/{sid}/close", headers=auth(owner))
    scale = _results(client, owner, sid)["questions"][1]
    hidden = [o for o in scale["options"] if o["count"] is None]
    assert len(hidden) >= 2 and "mean" not in scale and "median" not in scale
    assert {o["label"] for o in hidden} == {"not shown (small group)"}


def test_few_answers_to_an_optional_question_are_withheld(client, db, make_user):
    owner, sid = _live(client, make_user)
    for i in range(8):
        u = _old(make_user, f"p{i}")
        _opt_in(client, u)
        _answer(client, db, u, sid, text="only me" if i == 0 else None)
    client.post(f"/v1/surveys/{sid}/close", headers=auth(owner))
    r = client.get(f"/v1/surveys/{sid}/results", headers=auth(owner))
    assert "only me" not in r.text and r.json()["questions"][-1]["withheld"] is True


def test_group_poll_access_ends_with_membership(client, db, make_user):
    author = make_user("author")
    other = make_user("other")
    gid = cg.create_group(db, "Lab", other.id, [author.id]).id
    people = [make_user(f"m{i}") for i in range(3)]
    for p in people:
        cg.add_member(db, gid, p.id)
    db.commit()
    sid = client.post("/v1/surveys", json={"audience": "group", "group_id": gid, "title": "Lunch?", "questions": [
        {"type": "single", "text": "Today?", "options": ["yes", "no"]}]}, headers=auth(author)).json()["id"]
    client.post(f"/v1/surveys/{sid}/publish", headers=auth(author))
    for p in people:
        client.get(f"/v1/surveys/{sid}/take", headers=auth(p))
        _backdate_start(db, sid)
        client.post(f"/v1/surveys/{sid}/answers", json={"answers": {"q1": "yes"}}, headers=auth(p))
    assert client.get(f"/v1/surveys/{sid}/comments", headers=auth(people[0])).status_code == 200
    cg.remove_member(db, gid, author.id)
    cg.remove_member(db, gid, people[0].id)
    db.commit()
    assert client.get(f"/v1/surveys/{sid}/comments", headers=auth(people[0])).status_code == 404
    assert client.get(f"/v1/surveys/{sid}/comments", headers=auth(author)).status_code == 404
    client.post(f"/v1/surveys/{sid}/close", headers=auth(author))
    assert client.get(f"/v1/surveys/{sid}/results", headers=auth(author)).status_code == 403


def test_stored_answers_have_no_identity_or_time(client, db, make_user):
    _, sid = _live(client, make_user)
    people = _people(client, db, make_user, sid, 2)
    columns = set(SurveyResponse.__table__.columns.keys())
    assert not columns & {"user_id", "created_at", "updated_at", "group_id"}
    for row in db.execute(select(SurveyResponse)).scalars():
        assert not any(p.id in json.dumps(row.answers) + row.respondent_tag for p in people)
