"""Overlay journals from every side: setting up, the board's consent, the desk, revising, withdrawing, publishing."""
import pytest

from agora.modules.publishing import journals as jm
from tests.publishing.helpers import Api, notes, reviewed

POLICIES = dict.fromkeys(jm.POLICY_KEYS, "Written by the board and agreed on.")
WHY = "The reviews are clear and the methods hold up."


@pytest.fixture(autouse=True)
def _flag(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_JOURNALS", "1")


@pytest.fixture
def adm(client, make_user):
    return Api(client, make_user("Admin"), "admin")


@pytest.fixture
def journal(client, adm, make_user):
    """An open journal: chief, handling editor, board member."""
    j = adm.post("/journals", 201, name="Open Physics", field="physics", policies=POLICIES)["id"]
    eds = [Api(client, make_user(n)) for n in ("Chief", "Handler", "Member")]
    for e, role in zip(eds, jm.ROLES, strict=True):
        adm.post(f"/journals/{j}/board", 201, user_id=e.user.id, role=role)
        e.post(f"/journals/{j}/board/answer", 204, accept=True)
    assert adm.post(f"/journals/{j}/activate", issn="2049-3630")["status"] == "active"
    return type("J", (), {"id": j, "chief": eds[0], "handler": eds[1], "member": eds[2], "url": f"/journals/{j}"})


@pytest.fixture
def paper(client, posted, make_user):
    ada = Api(client, posted.a1)
    reviewed(ada, Api(client, make_user("Rev")), posted.mid, anonymous=True)
    return type("P", (), {"id": posted.mid, "ada": ada, "alan": Api(client, posted.a2), "w": posted})


def _post_newest(paper):
    for u in (paper.ada, paper.alan):
        u.post(f"/manuscripts/{paper.id}/authors/confirm")
    paper.ada.post(f"/manuscripts/{paper.id}/preprint", 201)


def test_nobody_is_on_a_board_without_saying_yes(client, db, adm, make_user):
    j = adm.post("/journals", 201, name="J", field="x")["id"]
    u, stranger = Api(client, make_user("U")), Api(client, make_user("S"))
    adm.post(f"/journals/{j}/board", 201, user_id=u.user.id, role="editor_in_chief")
    assert notes(db, u.user.id)[0].data == {"journal_id": j}
    stranger.get(f"/journals/{j}", 404)  # still being set up
    assert stranger.get("/journals") == []
    seen = u.get(f"/journals/{j}")
    assert seen["my_invitation"] == "editor_in_chief" and seen["my_role"] is None and seen["board"] == [] and not seen["can_edit"]
    u.patch(f"/journals/{j}", 403, description="mine now")
    u.get(f"/journals/{j}/submissions", 403)
    stranger.post(f"/journals/{j}/board/answer", 404, accept=True)
    u.post(f"/journals/{j}/board/answer", 204, accept=False)
    u.get(f"/journals/{j}", 404)


def test_setting_up(client, adm, make_user, journal):
    assert [x["name"] for x in Api(client, make_user("Reader")).get("/journals")] == ["Open Physics"]
    other = adm.post("/journals", 201, name="Second", field="x", policies=POLICIES)["id"]
    adm.post(f"/journals/{other}/activate", 409, issn="2049-3630")  # taken
    adm.post("/journals", 400, name=" ", field="x")
    adm.post("/journals", 400, name="J", field="x", policies={"evil": "x"})
    assert adm.patch(f"/journals/{other}", policies={"ethics": "New words."})["policies"]["ethics"] == "New words."
    for path, body in (("board", {"user_id": "x", "role": "board_member"}), ("activate", {})):
        journal.chief.post(f"{journal.url}/{path}", 403, **body)
    assert jm.normalise_issn("2434561x") == "2434-561X"


def test_losing_the_board_pauses_the_journal(db, adm, journal, paper):
    journal.member.delete(f"{journal.url}/board/{journal.chief.user.id}", 403)
    journal.member.delete(f"{journal.url}/board/{journal.member.user.id}")
    assert adm.get(journal.url)["status"] == "paused"
    assert "publishing.journal_paused" in [n.kind for n in notes(db, journal.chief.user.id)]
    paper.ada.post(f"{journal.url}/submit", 409, manuscript_id=paper.id)
    adm.post(f"{journal.url}/board", 201, user_id=journal.member.user.id, role="board_member")
    adm.post(f"{journal.url}/activate", 409)
    journal.member.post(f"{journal.url}/board/answer", 204, accept=True)
    assert adm.post(f"{journal.url}/activate")["status"] == "active"


def test_author_submits_and_the_whole_way_to_publication(client, db, adm, journal, paper, _fake_clients):
    ada, alan = paper.ada, paper.alan
    assert "submit_journal" in ada.get(f"/manuscripts/{paper.id}")["can"]
    assert [c["id"] for c in journal.chief.get(f"{journal.url}/candidates")] == [paper.id]
    Api(client, paper.w.m).post(f"{journal.url}/submit", 403, manuscript_id=paper.id)
    sub = ada.post(f"{journal.url}/submit", 201, manuscript_id=paper.id)
    assert "integrity" not in sub and sub["origin"] == "author"
    ada.post(f"{journal.url}/submit", 409, manuscript_id=paper.id)
    assert journal.chief.get(f"{journal.url}/candidates") == []
    assert "publishing.submission_new" in [n.kind for n in notes(db, journal.handler.user.id)]
    s = f"{journal.url}/submissions/{sub['id']}"
    desk = journal.handler.get(s)
    assert desk["can"] == ["decide"] and desk["paper"]["content"] and desk["integrity"]["external"]
    assert desk["reviews"][0]["reviewer_alias"] == "Reviewer 1" and "reviewer_id" not in desk["reviews"][0]
    assert journal.member.get(s)["can"] == []
    journal.member.post(f"{s}/decision", 403, decision="accept", reasoning=WHY)
    ada.get(s, 403)

    # revise -> revision -> a new round -> resubmit
    journal.handler.post(f"{s}/decision", 201, decision="revise", reasoning=WHY)
    journal.handler.post(f"{s}/decision", 409, decision="accept", reasoning=WHY)  # nothing new to decide on
    ada.post(f"{s}/resubmit", 409)
    ada.post(f"/manuscripts/{paper.id}/revision", 201, content="# A better study")
    ada.post(f"{s}/resubmit", 409)
    assert ada.post(f"/manuscripts/{paper.id}/close-round")["status"] == "reviewed"
    ada.post(f"{s}/resubmit", 409)  # the new version is not approved and posted yet
    _post_newest(paper)
    back = ada.post(f"{s}/resubmit")
    assert back["status"] == "selected"
    assert journal.handler.get(s)["paper"]["content"] == "# A better study"
    ada.post(f"/manuscripts/{paper.id}/revision", 409, content="# changed again")  # not while editors read it

    journal.handler.post(f"{s}/decision", 201, decision="accept", reasoning=WHY)
    mine = ada.get(f"/manuscripts/{paper.id}/submissions")[0]
    assert [d["decision"] for d in mine["decisions"]] == ["revise", "accept"] and mine["decisions"][0]["editor_name"] == "Handler"
    journal.chief.post(f"{s}/publish", 409)
    ada.post(f"{s}/consent")
    assert [u.get(f"/manuscripts/{paper.id}/submissions")[0]["i_agreed"] for u in (ada, alan)] == [True, False]
    alan.post(f"{s}/consent")
    assert "publishing.submission_ready" in [n.kind for n in notes(db, journal.chief.user.id)]
    assert journal.chief.get(s)["can"] == ["publish"]
    out = journal.chief.post(f"{s}/publish")
    assert out["status"] == "published" and out["is_test"]
    assert ada.get(f"/manuscripts/{paper.id}")["status"] == "published"
    journal.chief.post(f"{s}/publish", 409)
    for path in ("withdraw", "consent"):
        ada.post(f"{s}/{path}", 409)
    ada.post(f"/manuscripts/{paper.id}/withdraw", 409, reason="too late")
    assert [a["manuscript_title"] for a in journal.member.get(journal.url)["articles"]] == ["A study"]
    page = client.get(f"/v1/publishing/public/papers/{paper.id}").json()
    assert page["articles"][0]["journal"] == "Open Physics" and page["articles"][0]["doi"] == out["doi"]
    url = _fake_clients.doi.registered[-1]["metadata"]["url"]
    assert url.endswith(f"/paper/{paper.id}#article-{sub['id']}") and "agora.local" not in url
    adm.patch(journal.url, 409, name="Renamed")


def test_consent_does_not_carry_over_to_another_journal(client, adm, journal, paper):
    s = f"{journal.url}/submissions/" + paper.ada.post(f"{journal.url}/submit", 201, manuscript_id=paper.id)["id"]
    paper.ada.post(f"{s}/consent", 409)  # nothing accepted yet
    journal.handler.post(f"{s}/decision", 201, decision="accept", reasoning=WHY)
    paper.ada.post(f"{s}/consent")
    paper.ada.post(f"{s}/withdraw")
    assert paper.ada.get(f"/manuscripts/{paper.id}")["status"] == "reviewed"
    again = paper.ada.post(f"{journal.url}/submit", 201, manuscript_id=paper.id)
    assert [c["agreed"] for c in again["consents"]] == [False, False]


def test_a_rejected_version_does_not_come_back(journal, paper):
    s = paper.ada.post(f"{journal.url}/submit", 201, manuscript_id=paper.id)["id"]
    journal.handler.post(f"{journal.url}/submissions/{s}/decision", 201, decision="reject", reasoning=WHY)
    paper.ada.post(f"{journal.url}/submit", 409, manuscript_id=paper.id)
    paper.ada.post(f"/manuscripts/{paper.id}/revision", 201, content="# v2")
    paper.ada.post(f"/manuscripts/{paper.id}/close-round")
    _post_newest(paper)
    paper.ada.post(f"{journal.url}/submit", 201, manuscript_id=paper.id)


def test_editor_selects_and_authors_say_no(db, journal, paper, posted):
    sub = journal.member.post(f"{journal.url}/submissions", 201, manuscript_id=paper.id)
    assert "publishing.journal_selected" in [n.kind for n in notes(db, posted.a2.id)]
    paper.alan.post(f"{journal.url}/submissions/{sub['id']}/withdraw")
    assert "publishing.submission_withdrawn" in [n.kind for n in notes(db, journal.chief.user.id)]


def test_private_manuscripts_look_like_unknown_ones(journal, paper, world):
    mid = paper.ada.post("/manuscripts", 201, group_id=world.g.id, title="Secret")["id"]
    a = journal.chief.post(f"{journal.url}/submissions", 409, manuscript_id=mid)
    b = journal.chief.post(f"{journal.url}/submissions", 409, manuscript_id="nope")
    assert a == b


def test_conflicted_editor_gets_a_neutral_reason(client, db, adm, journal, paper, posted):
    from agora.modules.moderation import service as mod

    mod.block(db, posted.a1.id, journal.handler.user.id)
    db.commit()
    s = paper.ada.post(f"{journal.url}/submit", 201, manuscript_id=paper.id)["id"]
    for r in (journal.handler.get(f"{journal.url}/submissions/{s}", 403),
              journal.handler.post(f"{journal.url}/submissions/{s}/decision", 403, decision="reject", reasoning=WHY)):
        assert "recuse" in r["detail"] and "block" not in r["detail"]
    assert adm.get("/admin/conflicts")[0]["reason"] == "blocked relationship with an author"


def test_everything_is_hidden_without_the_flag(client, monkeypatch, adm, journal, paper):
    monkeypatch.setenv("AGORA_FLAG_JOURNALS", "0")
    adm.get("/admin/journals", 404)
    journal.chief.get("/journals", 404)
    journal.chief.get(journal.url, 404)
    journal.chief.get(f"{journal.url}/submissions", 404)
    m = paper.ada.get(f"/manuscripts/{paper.id}")
    assert not m["journals_enabled"] and "submit_journal" not in m["can"]
