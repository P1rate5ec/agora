"""One open match-up at a time, one vote per pair, conflicts of interest, objections, limits."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core.ids import utcnow
from agora.modules.fieldverdict import service
from agora.modules.fieldverdict.blind import HIDDEN, hide_names
from agora.modules.fieldverdict.models import Answer, ConflictDeclaration, Matchup, Question
from tests.conftest import auth

from .helpers import FIELD, V, add_model, ask, collect, draw, verify, vote


@pytest.fixture
def stage(db, make_user, client, monkeypatch):
    admin, owner, j1, j2, j3 = (make_user(n) for n in ("Admin", "Owner", "J1", "J2", "J3"))
    verify(monkeypatch, owner, j1, j2, j3)
    add_model(client, admin, "Alpha", "Alpha AI")
    add_model(client, admin, "Beta", "Beta Co.")
    return admin, owner, j1, j2, j3


def skip(client, user, mid, reason):
    return client.post(f"{V}/matchups/{mid}/skip", json={"reason": reason}, headers=auth(user))


def test_a_refresh_shows_the_same_pair(db, client, stage):
    _a, owner, j1, *_ = stage
    for i in range(4):
        ask(client, owner, f"q{i}")
    collect(db, Alpha="one", Beta="two")
    first = draw(client, j1).json()
    assert all(draw(client, j1).json() == first for _ in range(5))
    assert skip(client, j1, first["matchup_id"], "cannot_judge").status_code == 200
    second = draw(client, j1).json()
    assert second["matchup_id"] != first["matchup_id"] and second["question"] != first["question"]
    assert vote(client, j1, first["matchup_id"]).status_code == 409  # a skipped pair is gone for good


def test_two_judges_pause_a_bad_question_and_its_author_is_told(db, client, stage):
    _a, owner, j1, j2, j3 = stage
    qid = ask(client, owner)
    collect(db, Alpha="one", Beta="two")
    third = draw(client, j3).json()["matchup_id"]
    assert skip(client, j1, draw(client, j1).json()["matchup_id"], "identifies_someone").status_code == 200
    db.expire_all()
    assert db.get(Question, qid).status == "active"
    skip(client, j2, draw(client, j2).json()["matchup_id"], "unclear")
    db.expire_all()
    assert db.get(Question, qid).status == "paused"
    [n] = client.get("/v1/notifications", headers=auth(owner)).json()["items"]
    assert n["kind"] == "fieldverdict.question_paused" and n["data"] == {"question_id": qid, "link": "/field-verdict?tab=questions"}
    assert vote(client, j3, third).status_code == 409 and draw(client, j3).status_code == 404


def test_declaring_a_conflict_withdraws_the_open_pair_and_binds_after_it_ends(db, client, stage):
    _a, owner, j1, *_ = stage
    ask(client, owner)
    collect(db, Alpha="one", Beta="two")
    mid = draw(client, j1).json()["matchup_id"]
    r = client.post(f"{V}/conflicts", json={"vendor": "beta co"}, headers=auth(j1))  # spelled differently
    assert r.json()["conflicts"][0]["source"] == "declared"
    assert vote(client, j1, mid).status_code == 409 and draw(client, j1).status_code == 404
    r = client.post(f"{V}/conflicts/withdraw", json={"vendor": "Beta Co."}, headers=auth(j1)).json()
    assert r["conflicts"][0]["ends_at"] and draw(client, j1).status_code == 404  # still binds for 90 days
    db.scalars(select(ConflictDeclaration)).one().ends_at = utcnow() - timedelta(days=1)
    db.commit()
    assert client.get(f"{V}/me", headers=auth(j1)).json()["conflicts"] == []
    assert client.post(f"{V}/conflicts/withdraw", json={"vendor": "Nobody"}, headers=auth(j1)).status_code == 404


def test_question_author_with_a_stake_never_supplies_that_makers_comparison(db, client, stage):
    _a, owner, j1, *_ = stage
    ask(client, owner)
    collect(db, Alpha="one", Beta="two")
    client.post(f"{V}/conflicts", json={"vendor": "Alpha AI"}, headers=auth(owner))
    assert draw(client, j1).status_code == 404


def test_own_questions_can_be_looked_at_but_never_count(db, client, stage):
    from agora.modules.fieldverdict import boards

    _a, owner, *_ = stage
    ask(client, owner)
    collect(db, Alpha="one", Beta="two")
    m = draw(client, owner, include_own=True).json()
    assert m["yours"] is True and vote(client, owner, m["matchup_id"]).status_code == 200
    assert boards.compute(db, FIELD)["votes"] == 0


def test_daily_limit(db, client, stage, monkeypatch):
    monkeypatch.setenv("AGORA_FIELDVERDICT_VOTES_PER_DAY", "2")
    _a, owner, j1, *_ = stage
    for i in range(3):
        ask(client, owner, f"q{i}")
    collect(db, Alpha="one", Beta="two")
    vote(client, j1, draw(client, j1).json()["matchup_id"])
    skip(client, j1, draw(client, j1).json()["matchup_id"], "cannot_judge")
    r = draw(client, j1)
    assert r.status_code == 429 and "tomorrow" in r.json()["detail"]


def test_a_member_can_only_add_so_many_questions(client, stage):
    _a, owner, *_ = stage
    for i in range(service.MAX_QUESTIONS_PER_DAY):
        ask(client, owner, f"q{i}")
    r = client.post(f"{V}/questions", json={"field": FIELD, "text": "more"}, headers=auth(owner))
    assert r.status_code == 409
    for bad in ({"text": "   "}, {"text": "q", "is_gold": True}):
        assert client.post(f"{V}/questions", json={"field": FIELD, **bad}, headers=auth(owner)).status_code == 400


def test_retire_and_delete_erase(db, client, stage):
    _a, owner, j1, j2, _j3 = stage
    q1, q2 = ask(client, owner, "first"), ask(client, owner, "second")
    collect(db, Alpha="one", Beta="two")
    mid = draw(client, j1).json()["matchup_id"]
    vote(client, j1, mid)
    assert client.post(f"{V}/questions/{q1}/retire", headers=auth(owner)).json() == {"id": q1, "status": "retired"}
    assert client.delete(f"{V}/questions/{q2}", headers=auth(owner)).status_code == 200
    db.expire_all()
    assert db.scalars(select(Answer)).all() == []  # the answers quote the question: gone too
    assert [q["text"] for q in client.get(f"{V}/questions/mine", headers=auth(owner)).json()] == ["first"]
    assert db.get(Question, q2).ciphertext == b"" and db.get(Question, q2).owner_id == "deleted"
    assert draw(client, j2).status_code == 404
    assert db.get(Matchup, mid).status == "voted"  # a vote already given still counts


def test_rotation_takes_questions_out(db, client, stage):
    admin, owner, j1, *_ = stage
    qid = ask(client, owner)
    collect(db, Alpha="one", Beta="two")
    db.get(Question, qid).retire_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert draw(client, j1).status_code == 404  # already before the job has run
    assert client.post(f"{V}/admin/rotate", headers=auth(admin, "admin")).json() == {"retired": 1}


def test_only_confirmed_papers_make_a_practitioner(db, make_user, monkeypatch):
    from agora.modules.integrations import api as integ

    works = [{"topics": [{"name": "t", "field": "Medicine"}], "unverified": True},
             {"topics": [{"name": "t", "field": "Structural  Biology"}]}]
    monkeypatch.setattr(integ, "works_for", lambda db_, uid: works)
    assert service.verified_fields(db, make_user("P").id) == {FIELD}


def test_text_is_stored_encrypted(db, client, stage):
    _a, owner, *_ = stage
    qid = ask(client, owner, "unpublished fold")
    assert b"unpublished" not in db.get(Question, qid).ciphertext


@pytest.mark.parametrize(("text", "want"), [
    ("As Claude, I think so.", f"As {HIDDEN}, I think so."),
    ("I'm GPT-4o, made by OpenAI.", f"I'm {HIDDEN}, made by {HIDDEN}."),
    ("Claude Shannon defined entropy.", "Claude Shannon defined entropy."),
    ("The alpha helix is stable.", "The alpha helix is stable."),
    ("I am Alpha. The alpha helix is stable.", f"I am {HIDDEN}. The alpha helix is stable."),
    ("Good answer.\n\nGemini 2.5 Pro", f"Good answer.\n\n{HIDDEN}"),
])
def test_answers_do_not_introduce_themselves(text, want):
    assert hide_names(text, ["Alpha"]) == want
