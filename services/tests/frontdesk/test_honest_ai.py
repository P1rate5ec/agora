"""What a reader is told about AI is true: no model without saying so, and no AI words under the author's name."""
from __future__ import annotations

import pytest

from agora.modules.frontdesk import answering, asking
from agora.modules.frontdesk.models import Desk, DeskQuestion
from agora.modules.moderation import service as moderation
from tests.conftest import auth

from .conftest import add_note, notices

Q = "What power did the generator use for wheat seeds?"
RAW = "CONFIDENCE: high\nThe generator for the wheat seeds was run at forty watts in every run we did [N1]."
DRAFT = "The generator for the wheat seeds was run at forty watts in every run we did"


@pytest.fixture
def model(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(answering, "call_llm", lambda db, o, m, confidential=False: calls.append(m[0]["content"]) or RAW)
    return calls


def _d(desk, path=""):
    return f"/v1/frontdesk/desks/{desk['id']}{path}"


def _set(client, author, desk, **s):
    assert client.patch(_d(desk), json=s, headers=auth(author)).status_code == 200


def _ask(client, desk, **over):
    r = client.post(f"/v1/frontdesk/public/{desk['slug']}/ask", json={"text": Q, **over})
    assert r.status_code == 200, r.text
    return r.json()


def _seen(client, desk, q):
    return client.post(f"/v1/frontdesk/public/{desk['slug']}/questions/{q['question_id']}/check", json={"asker_token": q["asker_token"]}).json()


def _note(client, author, desk, quotable=False):
    add_note(client, author, desk, "generator power wheat", "generator power for wheat seeds was forty watts", quotable)


def test_no_ai_means_no_question_ever_reaches_a_model(client, author, desk, model):
    _note(client, author, desk)
    _set(client, author, desk, ai_answers=False)
    assert client.get(f"/v1/frontdesk/public/{desk['slug']}").json()["ai_answers"] is False
    q = _ask(client, desk)
    draft = _d(desk, f"/questions/{q['question_id']}/draft")
    assert client.post(draft, headers=auth(author)).status_code == 409
    _set(client, author, desk, ai_answers=True)  # later on: this reader was still told "no AI answers here"
    r = client.post(draft, headers=auth(author))
    assert r.status_code == 409 and "told" in r.json()["detail"]
    late = _ask(client, desk, no_ai=True)  # and so was one who read a page from before the switch
    assert late["status"] == "escalated"
    assert client.get(_d(desk, f"/questions/{late['question_id']}"), headers=auth(author)).json()["ai_ok"] is False
    assert model == []


@pytest.mark.parametrize(("text", "from_draft", "by"), [
    (DRAFT + " [N1].", False, "approved"),
    (DRAFT + ". Argon helps.", False, "assisted"),
    ("Forty.", True, "assisted"),
    ("Ask the instrument maker, please.", False, "author"),
])
def test_an_answer_that_started_from_a_draft_says_so(client, author, desk, model, text, from_draft, by):
    _note(client, author, desk)  # private: the reader's question waits, the author asks for a draft
    q = _ask(client, desk)
    path = _d(desk, f"/questions/{q['question_id']}")
    assert client.post(f"{path}/draft", headers=auth(author)).json()["draft_answer"]
    r = client.post(f"{path}/answer", json={"text": text, "from_draft": from_draft, "publish": True}, headers=auth(author))
    assert r.json()["answered_by"] == by
    got = _seen(client, desk, q)
    assert ("AI" in got["label"], "[N1]" in got["answer"]) == (by != "author", False)
    page = client.get(f"/v1/frontdesk/public/{desk['slug']}").json()["top_questions"][0]
    assert page["label"] == got["label"]


def test_setting_a_draft_aside_does_not_launder_it(client, author, desk, model):
    _note(client, author, desk)
    path = _d(desk, f"/questions/{_ask(client, desk)['question_id']}")
    client.post(f"{path}/draft", headers=auth(author))
    assert client.post(f"{path}/dismiss", headers=auth(author)).json()["draft_answer"] == ""
    assert client.post(f"{path}/answer", json={"text": DRAFT}, headers=auth(author)).json()["answered_by"] == "approved"


def test_correcting_an_ai_answer_keeps_the_ai_in_the_label(client, author, desk, model):
    _note(client, author, desk, quotable=True)
    q = _ask(client, desk)
    assert q["answered_by"] == "desk" and "[N1]" in q["answer"] and q["citations"]
    path = _d(desk, f"/questions/{q['question_id']}/answer")
    fixed = client.post(path, json={"text": DRAFT.replace("forty", "fifty"), "replace": True}, headers=auth(author)).json()
    assert fixed["answered_by"] == "assisted"
    own = client.post(path, json={"text": "Please read the methods section.", "replace": True}, headers=auth(author)).json()
    assert own["answered_by"] == "author"


def test_an_approved_draft_does_not_point_at_a_private_note(client, author, desk, model):
    _note(client, author, desk)
    q = _ask(client, desk)
    path = _d(desk, f"/questions/{q['question_id']}")
    client.post(f"{path}/draft", headers=auth(author))
    assert client.post(f"{path}/approve", json={}, headers=auth(author)).status_code == 200
    got = _seen(client, desk, q)
    assert "[" not in got["answer"] and got["answer"].startswith("The generator") and got["citations"] == []
    note = client.post(f"{path}/save-note", headers=auth(author)).json()
    assert "[N1]" not in note["body"]


def test_a_source_made_private_later_leaves_no_mark(client, author, desk, model):
    n = add_note(client, author, desk, "generator power wheat", "generator power for wheat seeds was forty watts", True)
    q = _ask(client, desk)
    client.patch(_d(desk, f"/notes/{n['id']}"), json={"quotable": False}, headers=auth(author))
    got = _seen(client, desk, q)
    assert got["citations"] == [] and "[" not in got["answer"]


# ---- helpers, summaries, closing
@pytest.mark.parametrize("by_owner", [True, False])
def test_a_block_ends_the_helping(client, db, author, desk, make_user, by_owner):
    h = make_user("Helper")
    client.post(_d(desk, "/staff"), json={"user_id": h.id}, headers=auth(author))
    assert client.post(_d(desk, "/staff/accept"), headers=auth(h)).status_code == 200
    moderation.block(db, *((author.id, h.id) if by_owner else (h.id, author.id)))
    db.commit()
    _note(client, author, desk)
    for path in ("", "/notes", "/questions", "/stats"):
        assert client.get(_d(desk, path), headers=auth(h)).status_code == 404
    assert client.get("/v1/frontdesk/desks/mine", headers=auth(h)).json() == []
    _set(client, author, desk, ai_answers=False)
    _ask(client, desk)
    assert {n["user_id"] for n in notices(db) if n["kind"] == "frontdesk.question"} == {author.id}


def test_a_summary_can_be_asked_for_while_away(client, author, desk):
    _set(client, author, desk, ai_answers=False, away=True)
    _ask(client, desk)
    assert client.post(_d(desk, "/digest/send"), headers=auth(author)).json() == {"sent": 1}
    assert client.post(_d(desk, "/digest/send"), headers=auth(author)).json() == {"sent": 0}


def test_refused_invitations_are_counted(client, author, desk):
    codes = [client.post(_d(desk, "/staff"), json={"user_id": f"nobody{i}"}, headers=auth(author)).status_code for i in range(41)]
    assert codes == [404] * 40 + [429]


def test_a_desk_closed_while_someone_asks_keeps_nothing(client, db, author, desk):
    from fastapi import HTTPException

    d = db.get(Desk, desk["id"])
    assert client.delete(_d(desk), headers=auth(author)).status_code == 200
    with pytest.raises(HTTPException) as e:
        asking.submit(db, d, Q, None, "1.2.3.4")
    db.rollback()
    assert e.value.status_code == 404 and db.query(DeskQuestion).count() == 0


def test_a_hidden_desk_does_not_shorten_my_questions(client, db, author, desk, make_user):
    me, others = make_user("Me"), [make_user(f"O{i}") for i in range(4)]
    for i, o in enumerate(others):
        d = Desk(paper_key=f"doi:{i}", slug=f"s{i}", title="T", owner_id=o.id, verified=True)
        db.add(d)
        db.flush()
        db.add(DeskQuestion(desk_id=d.id, asker_id=me.id, text="Why?"))
    moderation.block(db, me.id, others[2].id)
    db.commit()
    first = client.get("/v1/frontdesk/asked?limit=2", headers=auth(me)).json()
    rest = client.get("/v1/frontdesk/asked?limit=2&offset=2", headers=auth(me)).json()
    assert (len(first["items"]), first["more"], len(rest["items"]), rest["more"]) == (2, True, 1, False)
