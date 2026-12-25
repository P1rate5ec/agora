"""Attacks on anonymity: an owner comparing everything they were ever shown, and somebody reading the database."""
import itertools
import random

import pytest
from sqlalchemy import select, text

from agora.core import groups as cg
from agora.core.db import Base
from agora.modules.surveys import cohorts, results
from agora.modules.surveys import service as svc
from agora.modules.surveys.models import Survey, SurveyResponse
from tests.conftest import auth
from tests.surveys.test_anonymity import _live, _results, free  # noqa: F401 - `free` is a fixture
from tests.surveys.test_surveys import _backdate_start, _old, _opt_in

Q = [{"id": "must", "type": "text", "text": "Must"}, {"id": "may", "type": "text", "text": "May", "required": False},
     {"id": "rare", "type": "text", "text": "Rare", "required": False}]


def _survey(db, audience="agora", min_k=5):
    s = Survey(owner_id="owner", audience=audience, title="T", questions=Q, status="live", salt="x", min_k=min_k,
               group_id=None, response_seq=0)
    db.add(s)
    db.flush()
    return s


def _shown(db, s):
    """Per question, the set of people whose answers are in the totals (each answer is a unique text)."""
    r = results.results(db, s.id, "owner")
    if not r["released"]:
        return {q["id"]: frozenset() for q in Q}
    return {q["id"]: frozenset(q["answers"]) for q in r["questions"]}


def _atoms(history):
    """People the attacker cannot tell apart: same presence in every total they have ever seen."""
    groups: dict[tuple, int] = {}
    for person in set().union(*history):
        key = tuple(person in seen for seen in history)
        groups[key] = groups.get(key, 0) + 1
    return groups.values()


@pytest.mark.parametrize("seed", range(40))
def test_random_histories_never_isolate_fewer_than_five_people(db, monkeypatch, seed):
    rnd = random.Random(seed)
    monkeypatch.setattr(cg, "is_member", lambda *_: True)
    audience = "group" if seed % 8 == 7 else "agora"
    s = _survey(db, audience, min_k=rnd.choice([5, 6, 10, 13]) if audience == "agora" else 5)
    inside, history = [], []
    for step in range(rnd.randint(20, 90)):
        if inside and rnd.random() < 0.2:
            tag = inside.pop(rnd.randrange(len(inside)))
            cohorts.remove(db, s, db.scalars(select(SurveyResponse).where(SurveyResponse.respondent_tag == tag)).one())
        else:
            tag = f"p{step}"
            answers = {"must": tag} | ({"may": tag} if rnd.random() < 0.4 else {}) | ({"rare": tag} if rnd.random() < 0.08 else {})
            cohorts.add(db, s, tag, answers, excluded=rnd.random() < 0.05)
            inside.append(tag)
        history.append(_shown(db, s))
    s.status = "closed"
    history.append(_shown(db, s))
    for tag in rnd.sample(inside, min(4, len(inside))):  # accounts deleted after closing
        cohorts.remove(db, s, db.scalars(select(SurveyResponse).where(SurveyResponse.respondent_tag == tag)).one())
        history.append(_shown(db, s))
        assert not any(tag in people for people in history[-1].values())
    for q in Q:
        sizes = _atoms([h[q["id"]] for h in history])
        assert all(n >= 5 for n in sizes), (q["id"], sorted(sizes))
    everything = [frozenset((q, p) for q, people in h.items() for p in people) for h in history if h["must"]]
    assert all(len(h) >= s.min_k for h in everything)


def test_every_update_is_at_least_as_large_as_the_promised_minimum(db):
    s = _survey(db, min_k=12)
    seen = set()
    for i in range(80):
        cohorts.add(db, s, f"p{i}", {"must": f"p{i}"}, False)
        seen.add(len(_shown(db, s)["must"]))
    assert sorted(seen) == [0, 12, 24, 36, 48, 60]


@pytest.mark.parametrize("counts,expected", [
    ([10, 0], ["8 or more", "fewer than 3"]), ([9, 1], ["8 or more", "fewer than 3"]), ([8, 2], ["8 or more", "fewer than 3"]),
    ([7, 3], [7, 3]), ([5, 5, 0], [5, 5, 0]),
])
def test_agreement_is_never_reported_as_everyone(counts, expected):
    cells = results._options(dict(enumerate(counts)), True, sum(counts))
    assert [c["count"] if c["count"] is not None else c["label"] for c in cells] == expected


def _range(cell, people):
    """What a published cell says: lowest and highest count it allows."""
    label = cell.get("label")
    if cell["count"] is not None:
        return cell["count"], cell["count"]
    return (0, 2) if label == "fewer than 3" else (0, people) if label.startswith("not shown") else (int(label.split()[0]), people)


@pytest.mark.parametrize("options", [2, 3, 4])
def test_no_hidden_count_follows_from_the_other_cells(options):
    """Every small table: adding up the published cells never pins a hidden count down to one number."""
    for total in range(5, 14):
        for c in itertools.product(range(total + 1), repeat=options):
            if sum(c) != total:
                continue
            cells = results._options(dict(enumerate(c)), True, total)
            ranges = [_range(x, total) for x in cells]
            for i, x in enumerate(cells):
                if x["count"] is None:
                    rest = [r for j, r in enumerate(ranges) if j != i]
                    low = max(ranges[i][0], total - sum(r[1] for r in rest))
                    high = min(ranges[i][1], total - sum(r[0] for r in rest))
                    assert low < high, (c, cells)


def test_the_same_number_from_everyone_is_not_reported():
    q = {"id": "n", "type": "number", "text": "Hours?"}
    assert "mean" not in results._summarise(q, [40, 40, 40, 40, 12], False)
    assert results._summarise(q, [40, 40, 38, 41, 12], False)["mean"] == 34.2


def test_one_new_number_cannot_be_subtracted_out(client, db, make_user):
    owner, sid = _live(client, make_user, questions=[
        {"type": "single", "text": "Ok?", "options": ["yes", "no"]},
        {"type": "number", "text": "Salary?", "required": False}])
    pays = [10, 20, 30, 40, 50] + [77] + [None] * 14
    seen = []
    for i, pay in enumerate(pays):
        u = _old(make_user, f"p{i}")
        _opt_in(client, u)
        client.get(f"/v1/surveys/{sid}/take", headers=auth(u))
        _backdate_start(db, sid)
        answers = {"q1": "yes", **({"q2": pay} if pay else {})}
        assert client.post(f"/v1/surveys/{sid}/answers", json={"consent": True, "answers": answers}, headers=auth(u)).status_code == 200
        r = _results(client, owner, sid)
        if r["released"]:
            seen.append((r["questions"][1]["answered"], r["questions"][1].get("mean")))
    client.post(f"/v1/surveys/{sid}/close", headers=auth(owner))
    q = _results(client, owner, sid)["questions"][1]
    seen.append((q["answered"], q.get("mean")))
    answered = sorted({n for n, _ in seen})
    assert all(b - a >= 5 for a, b in itertools.pairwise(answered)), seen


# ---------- a copy of the database, without the server's key ----------

def _rows_naming(db, user_id):
    """Every table row that contains a member's id: what somebody with a database copy can start from."""
    out = []
    for name, table in Base.metadata.tables.items():
        for row in db.execute(select(table)).mappings():
            if any(user_id in str(v) for v in row.values()):
                out.append((name, dict(row)))
    return out


def test_database_copy_does_not_lead_from_a_person_to_their_answers(client, db, make_user):
    _, sid = _live(client, make_user)
    people = []
    before = db.get(Survey, sid).updated_at
    for i in range(6):
        u = _old(make_user, f"p{i}")
        _opt_in(client, u)
        client.get(f"/v1/surveys/{sid}/take", headers=auth(u))
        _backdate_start(db, sid)
        client.post(f"/v1/surveys/{sid}/answers", headers=auth(u),
                    json={"consent": True, "answers": {"q1": "yes", "q2": 3, "q3": "blue", "q4": f"text {i}"}})
        people.append(u)
    client.post(f"/v1/surveys/{sid}/reaction", json={"value": "like"}, headers=auth(people[2]))
    client.post(f"/v1/surveys/{sid}/report", json={"reason": "odd wording here"}, headers=auth(people[2]))
    client.post(f"/v1/surveys/{sid}/comments", json={"text": "Hello"}, headers=auth(people[2]))
    db.expire_all()
    assert db.get(Survey, sid).updated_at == before  # does not record when somebody answered
    named = _rows_naming(db, people[2].id)
    assert not [r for t, r in named if t == "moderation_rate_events" and r["action"] == "surveys.answer"]
    tags = {r.respondent_tag for r in db.scalars(select(SurveyResponse))}
    for table in ("surveys_reports", "surveys_reactions", "surveys_starts"):  # no shared tag to follow
        linked = {v for row in db.execute(text(f"select * from {table}")).mappings() for v in row.values()}
        assert not linked & tags, table


def test_arrival_order_is_not_kept(db):
    s = _survey(db, min_k=10)
    for i in range(19):
        cohorts.add(db, s, f"p{i}", {"must": f"p{i}"}, False)
    order = [r.respondent_tag for r in db.scalars(select(SurveyResponse).order_by(SurveyResponse.seq))]
    assert sorted(order) == sorted(f"p{i}" for i in range(19)) and order != [f"p{i}" for i in range(19)]
    assert sorted(r.seq for r in db.scalars(select(SurveyResponse))) == list(range(1, 20))


def test_daily_limit_still_holds_under_the_keyed_name(client, db, make_user, monkeypatch):
    monkeypatch.setattr("agora.modules.surveys.taking.MAX_ANSWERS_PER_DAY", 1)
    u = _old(make_user, "busy")
    _opt_in(client, u)
    codes = []
    for i in range(2):
        _, sid = _live_named(client, make_user, f"owner{i}")
        client.get(f"/v1/surveys/{sid}/take", headers=auth(u))
        _backdate_start(db, sid)
        codes.append(client.post(f"/v1/surveys/{sid}/answers", headers=auth(u),
                                 json={"consent": True, "answers": {"q1": "yes", "q2": 3, "q3": "blue"}}).status_code)
    assert codes == [200, 409]


def _live_named(client, make_user, name):
    from tests.surveys.test_surveys import _draft
    owner = _old(make_user, name)
    sid = _draft(client, owner, min_k=5)
    client.post(f"/v1/surveys/{sid}/publish", headers=auth(owner))
    return owner, sid


def test_small_group_poll_shows_nothing_and_unanimity_is_softened(client, db, make_user):
    admin = make_user("admin")
    gid = cg.create_group(db, "Lab", admin.id).id
    members = [make_user(f"m{i}") for i in range(5)]
    for m in members:
        cg.add_member(db, gid, m.id)
    db.commit()
    for voters, released in ((4, False), (5, True)):
        sid = client.post("/v1/surveys", json={"audience": "group", "group_id": gid, "title": "Happy here?", "min_k": 3,
                                               "questions": [{"type": "single", "text": "Happy?", "options": ["yes", "no"]}]},
                          headers=auth(admin)).json()["id"]
        client.post(f"/v1/surveys/{sid}/publish", headers=auth(admin))
        for m in members[:voters]:
            client.get(f"/v1/surveys/{sid}/take", headers=auth(m))
            _backdate_start(db, sid)
            client.post(f"/v1/surveys/{sid}/answers", json={"answers": {"q1": "no"}}, headers=auth(m))
        client.post(f"/v1/surveys/{sid}/close", headers=auth(admin))
        r = client.get(f"/v1/surveys/{sid}/results", headers=auth(admin)).json()
        assert r["released"] is released
        if released:
            assert r["questions"][0]["options"] == [{"option": "yes", "count": None, "label": "fewer than 3"},
                                                    {"option": "no", "count": None, "label": "3 or more"}]


def test_reach_edges_move_with_the_targeting(db):
    from agora.modules.surveys.models import SurveyPrefs
    for i in range(25):
        db.add(SurveyPrefs(user_id=f"u{i}", opted_in=True, interests=["x"]))
    seen = set()
    for i in range(30):
        s = _survey(db)
        s.targeting = {"fields": ["x", f"t{i}"], "topics": []}
        db.flush()
        seen.add(svc.reach_estimate(db, s.id, "owner")["reach"])
    assert seen == {"fewer than 25", "25 to 100"}
