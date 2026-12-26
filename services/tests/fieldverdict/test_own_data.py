"""A member's copy of their data, and what is left when they leave."""
from __future__ import annotations

from sqlalchemy import select

from agora.core import events
from agora.modules.fieldverdict import api, boards
from agora.modules.fieldverdict.models import Answer, ConflictDeclaration, Matchup, Question
from tests.conftest import auth

from .helpers import FIELD, V, add_model, ask, collect, draw, verify, vote


def test_export_and_leave(db, make_user, client, monkeypatch):
    admin, p1, p2 = make_user("Admin"), make_user("P1"), make_user("P2")
    verify(monkeypatch, p1, p2)
    for name in ("Alpha", "Beta", "Gamma"):
        add_model(client, admin, name, f"{name} Co")
    ask(client, p1, "mine")
    ask(client, p2, "theirs")
    collect(db, Alpha="one", Beta="two", Gamma="three")
    for _ in range(3):
        vote(client, p1, draw(client, p1).json()["matchup_id"])
    draw(client, p2)  # stays open
    client.post(f"{V}/conflicts", json={"vendor": "Gamma Co"}, headers=auth(p1))
    out = api.export_user_data(db, p1.id)
    assert out["questions"][0]["text"] == "mine" and len(out["votes"]) == 3 and out["conflicts"] == ["Gamma Co"]
    before = boards.compute(db, FIELD)["votes"]
    events.publish(db, "user.deleted", {"user_id": p1.id})
    db.commit()
    assert api.export_user_data(db, p1.id) == {"questions": [], "votes": [], "conflicts": []}
    assert not [q for q in db.scalars(select(Question)) if q.owner_id == p1.id]
    erased = db.scalars(select(Question).where(Question.owner_id == "deleted")).one()
    assert erased.ciphertext == b"" and not db.scalars(select(Answer).where(Answer.question_id == erased.id)).all()
    assert db.scalars(select(ConflictDeclaration)).all() == []
    votes = db.scalars(select(Matchup).where(Matchup.status == "voted")).all()
    assert len(votes) == 3 and p1.id not in {v.voter_id for v in votes} and len({v.voter_id for v in votes}) == 1
    # votes their conflict kept out stay out once the declaration is gone
    assert boards.compute(db, FIELD)["votes"] == before == 1
    assert draw(client, p2).status_code == 404  # the open pair on their question is withdrawn
