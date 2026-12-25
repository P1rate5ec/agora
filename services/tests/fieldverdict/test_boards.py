"""The public ranking: minimums, checks, uncertainty, and that it cannot be steered or read vote by vote."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core.ids import utcnow
from agora.modules.fieldverdict import boards
from agora.modules.fieldverdict.models import Board, ConflictDeclaration, Matchup

from .helpers import FIELD, V, model_row, seed_votes


@pytest.fixture
def small(monkeypatch):
    monkeypatch.setenv("AGORA_FIELDVERDICT_MIN_VOTERS", "3")
    monkeypatch.setenv("AGORA_FIELDVERDICT_MIN_VOTES", "3")


def gold(db, qid, judge, ok):
    db.add(Matchup(voter_id=judge, field=FIELD, question_id=qid, left_answer_id="x", right_answer_id="y", left_model_id="a",
                   right_model_id="__decoy__", choice="A" if ok else "B", is_gold=True, gold_passed=ok, status="voted",
                   pair_key=f"{qid}{judge}"))


def test_nothing_is_published_below_the_minimum(db, client):
    a, b = model_row(db, "A"), model_row(db, "B")
    seed_votes(db, [("j1", a.id, b.id, "A")])
    out = client.get(f"{V}/leaderboard/{FIELD}").json()
    assert out["published"] is False and out["models"] == [] and out["min_voters"] == 30


def test_unknown_field_is_empty_and_stores_nothing(db, client):
    out = client.get(f"{V}/leaderboard/made-up").json()
    assert out["published"] is False and out["computed_at"] is None
    assert db.query(Board).count() == 0


def test_a_single_vote_never_moves_the_published_ranking(db, client, small):
    a, b = model_row(db, "A"), model_row(db, "B")
    seed_votes(db, [(f"j{i}", a.id, b.id, "A") for i in range(6)])
    first = client.get(f"{V}/leaderboard/{FIELD}").json()
    db.add(Matchup(voter_id="late", field=FIELD, question_id="q", left_answer_id="l", right_answer_id="r", left_model_id=a.id,
                   right_model_id=b.id, choice="B", status="voted", pair_key="late"))
    db.commit()
    assert client.get(f"{V}/leaderboard/{FIELD}").json() == first
    assert boards.refresh(db) == 0
    assert boards.refresh(db, utcnow() + timedelta(hours=25)) == 1
    db.commit()
    assert client.get(f"{V}/leaderboard/{FIELD}").json()["votes"] == 7


def test_failed_checks_exclude_a_judge_but_a_debatable_check_does_not(db, small):
    a, b = model_row(db, "A"), model_row(db, "B")
    seed_votes(db, [(f"j{i}", a.id, b.id, "A") for i in range(8)] + [("bad", a.id, b.id, "B")])
    for q in ("g1", "g2", "g3"):
        for i in range(4):
            gold(db, q, f"j{i}", True)
        gold(db, q, "bad", False)
    db.commit()
    assert boards.voter_quality(db, FIELD)["bad"] == 0.0 and boards.compute(db, FIELD)["voters"] == 8
    # checks that most people "fail" are bad checks: nobody is thrown out over them
    for q in ("d1", "d2", "d3"):
        for i in range(4):
            gold(db, q, f"j{i + 4}", False)
    db.commit()
    assert boards.compute(db, FIELD)["voters"] == 8


def test_one_busy_judge_cannot_set_the_ranking(db, small, monkeypatch):
    a, b = model_row(db, "A"), model_row(db, "B")
    monkeypatch.setattr(boards, "VOTES_PER_JUDGE", 2)
    seed_votes(db, [("busy", b.id, a.id, "A")] * 40 + [(f"j{i}", a.id, b.id, "A") for i in range(8)])
    out = boards.compute(db, FIELD)
    assert out["models"][0]["model"] == "A" and out["votes"] == 48


def test_votes_on_a_conflicted_maker_stop_counting(db, small):
    a, b, c = model_row(db, "A"), model_row(db, "B"), model_row(db, "C")
    seed_votes(db, [(f"j{i}", x, y, "A") for i in range(4) for x, y in ((a.id, b.id), (b.id, c.id))])
    assert boards.compute(db, FIELD)["votes"] == 8
    db.add(ConflictDeclaration(user_id="j0", vendor="a inc"))
    db.commit()
    assert boards.compute(db, FIELD)["votes"] == 7


def test_unclear_order_is_shown_as_a_range_of_places(db, small):
    a, b, c = model_row(db, "A"), model_row(db, "B"), model_row(db, "C")
    rows = [(f"j{i}", a.id, b.id, "A" if i % 2 else "B") for i in range(20)]
    rows += [(f"j{i}", x.id, c.id, "A") for i in range(20) for x in (a, b)]
    seed_votes(db, rows)
    out = {m["model"]: m for m in boards.compute(db, FIELD)["models"]}
    assert out["A"]["rank_range"] == [1, 2] == out["B"]["rank_range"] and out["C"]["rank_range"] == [3, 3]
    assert all(m["ci"][0] <= m["rating"] <= m["ci"][1] for m in out.values())


def test_models_never_compared_with_the_rest_are_not_ranked(db, small):
    a, b, c, d, e = (model_row(db, x) for x in "ABCDE")
    seed_votes(db, [(f"j{i}", x.id, y.id, "A") for i in range(6) for x, y in ((a, b), (b, c), (d, e))])
    out = boards.compute(db, FIELD)
    assert {m["model"] for m in out["models"]} == {"A", "B", "C"} and out["waiting"] == ["D", "E"]


def test_paused_models_leave_the_ranking(db, small):
    a, b, c = model_row(db, "A"), model_row(db, "B"), model_row(db, "C", active=False)
    seed_votes(db, [(f"j{i}", x.id, y.id, "A") for i in range(6) for x, y in ((a, b), (b, c))])
    out = boards.compute(db, FIELD)
    assert [m["model"] for m in out["models"]] == ["A", "B"] and out["waiting"] == []
