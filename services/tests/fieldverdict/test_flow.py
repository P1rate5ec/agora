"""The whole way over HTTP: questions, answers, blind votes, the public ranking."""
from __future__ import annotations

import pytest

from agora.modules.houseexam.runners import FakeRunner
from tests.conftest import auth

from .helpers import FIELD, V, add_model, answers, ask, collect, draw, verify, vote


def test_end_to_end(db, make_user, client, monkeypatch):
    monkeypatch.setenv("AGORA_FIELDVERDICT_MIN_VOTERS", "2")
    monkeypatch.setenv("AGORA_FIELDVERDICT_MIN_VOTES", "2")
    admin, p1, p2, p3 = (make_user(n) for n in ("Admin", "P1", "P2", "P3"))
    stranger, employee = make_user("S"), make_user("V", email="v@research.alpha.ai")
    verify(monkeypatch, p1, p2, p3, employee)
    add_model(client, admin, "Alpha", "AlphaAI", ["alpha.ai"])
    add_model(client, admin, "Beta", "BetaCo")
    add_model(client, admin, "Leaky", "L", zero_retention=False)
    assert client.post(f"{V}/questions", json={"field": FIELD, "text": "Q?"}, headers=auth(stranger)).status_code == 403
    assert draw(client, stranger).status_code == 403
    for i in range(3):
        ask(client, p1, f"secret q {i}")
    leaky = FakeRunner(default="leaky")
    from agora.modules.fieldverdict import runners
    with answers(Alpha="great answer", Beta="weak answer"):
        runners.set_runner_override("fake:Leaky", leaky)
        try:
            r = client.post(f"{V}/admin/fields/{FIELD}/collect", headers=auth(admin, "admin"))
        finally:
            runners.set_runner_override("fake:Leaky", None)
    assert r.json() == {"answers_created": 6}
    assert leaky.seen == []  # its maker's terms do not promise zero retention
    assert draw(client, p1).status_code == 404  # only their own questions are there
    assert draw(client, employee).status_code == 404  # e-mail at the maker (also a subdomain)
    assert client.get(f"{V}/me", headers=auth(employee)).json()["conflicts"] == [
        {"vendor": "AlphaAI", "source": "email", "ends_at": None}]
    for judge in (p2, p3):
        for n in range(3):
            m = draw(client, judge).json()
            assert set(m) == {"matchup_id", "question_id", "field", "question", "answer_a", "answer_b", "yours"}
            r = vote(client, judge, m["matchup_id"], "A" if m["answer_a"] == "great answer" else "B")
            assert r.status_code == 200 and r.json()["left_today"] == 59 - n
            assert vote(client, judge, m["matchup_id"]).status_code == 409
        assert draw(client, judge).status_code == 404  # each pair once
    board = client.get(f"{V}/leaderboard/{FIELD}").json()  # public: no sign-in
    assert board["published"] and [m["model"] for m in board["models"]] == ["Alpha", "Beta"]
    assert board["voters"] == 2 and board["votes"] == 6 and "secret" not in str(board) and p2.id not in str(board)
    assert client.get(f"{V}/leaderboard").json()[0]["field"] == FIELD
    me = client.get(f"{V}/me", headers=auth(p2)).json()
    assert me["fields"] == [{"field": FIELD, "your_votes": 3, "live_questions": 3}]
    assert [q["votes"] for q in client.get(f"{V}/questions/mine", headers=auth(p1)).json()] == [2, 2, 2]


def test_who_may_do_what(db, make_user, client, monkeypatch):
    admin, p1, p2 = make_user("Admin"), make_user("P1"), make_user("P2")
    bot = make_user("Bot", is_agent=True)
    verify(monkeypatch, p1, p2, bot)
    add_model(client, admin, "Alpha", "A")
    add_model(client, admin, "Beta", "B")
    qid = ask(client, p1)
    collect(db, Alpha="one", Beta="two")
    mid = draw(client, p2).json()["matchup_id"]
    robot = auth(bot)
    for method, path, body in (("get", "/questions/mine", None), ("post", "/questions", {"field": FIELD, "text": "x"}),
                               ("get", f"/fields/{FIELD}/matchup", None), ("post", f"/matchups/{mid}/vote", {"choice": "A"}),
                               ("post", f"/matchups/{mid}/skip", {"reason": "unclear"}), ("post", "/conflicts", {"vendor": "A"}),
                               ("delete", f"/questions/{qid}", None)):
        kw = {"json": body} if body else {}
        assert getattr(client, method)(V + path, **kw).status_code in (401, 403), path
        assert getattr(client, method)(V + path, headers=robot, **kw).status_code == 403, path
    # another member cannot vote with, skip, retire or delete what is not theirs
    assert vote(client, p1, mid).status_code == 404
    assert client.post(f"{V}/matchups/{mid}/skip", json={"reason": "unclear"}, headers=auth(p1)).status_code == 404
    assert client.post(f"{V}/questions/{qid}/retire", headers=auth(p2)).status_code == 404
    assert client.delete(f"{V}/questions/{qid}", headers=auth(p2)).status_code == 404
    for method, path in (("get", "/admin/models"), ("post", "/admin/rotate"), ("post", f"/admin/fields/{FIELD}/collect")):
        assert getattr(client, method)(V + path, headers=auth(p1)).status_code == 403
    assert client.post(f"{V}/matchups/{mid}/vote", json={"choice": "C"}, headers=auth(p2)).status_code == 422


def test_while_the_feature_is_off_nothing_runs(db, monkeypatch):
    """The routes answering 404 is covered for every module by tests/release; this is the job and the functions."""
    from agora.core.release_gate import FeatureUnavailable
    from agora.modules.fieldverdict import api

    monkeypatch.setenv("AGORA_FEATURE_FIELDVERDICT", "off")
    with pytest.raises(FeatureUnavailable):
        api.leaderboard(db, FIELD)
    api.export_user_data(db, "someone")  # a member's own copy keeps working
