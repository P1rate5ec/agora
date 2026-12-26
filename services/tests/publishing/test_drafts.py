"""Writing: drafts, versions, author confirmation, deleting, withdrawing, export."""
import pytest

from agora.core import groups
from tests.publishing.helpers import Api, notes


@pytest.fixture
def ada(client, world):
    return Api(client, world.a1)


@pytest.fixture
def alan(client, world):
    return Api(client, world.a2)


def _draft(ada, world, **kw):
    return ada.post("/manuscripts", 201, **{"group_id": world.g.id, "title": "T", "abstract": "A", "content": "one\ntwo", **kw})["id"]


def _ready(ada, world, *users, **kw):
    mid = _draft(ada, world, **kw)
    ada.post(f"/manuscripts/{mid}/authors/sync", manual=[{"user_id": u.id, "roles": []} for u in users])
    ada.post(f"/manuscripts/{mid}/ready")
    return mid


def test_confirmation_belongs_to_one_text(client, db, world, ada, alan):
    """What the authors confirmed must be what is posted: any change asks them again."""
    mid = _ready(ada, world, world.a1, world.a2)
    assert [n.kind for n in notes(db, world.a2.id)] == ["publishing.confirm_authorship"]
    ms = alan.get(f"/manuscripts/{mid}")
    assert "confirm" in ms["can"] and "post" not in ms["can"] and ms["waiting_for"] == ["Ada Lovelace", "Alan Turing"]
    alan.post(f"/manuscripts/{mid}/authors/confirm", version_id=ms["versions"][-1]["id"])
    ada.post(f"/manuscripts/{mid}/authors/confirm")
    assert "post" in ada.get(f"/manuscripts/{mid}")["can"]
    ada.post(f"/manuscripts/{mid}/versions", 201, content="Completely different claims")
    after = ada.get(f"/manuscripts/{mid}")
    assert after["status"] == "draft" and not any(a["confirmed"] for a in after["authors"])
    assert "publishing.reopened" in [n.kind for n in notes(db, world.a2.id)]
    # confirming a text that changed meanwhile is refused
    ada.post(f"/manuscripts/{mid}/ready")
    alan.post(f"/manuscripts/{mid}/authors/confirm", 409, version_id=ms["versions"][-1]["id"])
    for change in ({"title": "Other"}, {"abstract": "Other"}):
        for u in (ada, alan):
            u.post(f"/manuscripts/{mid}/authors/confirm")
        ada.patch(f"/manuscripts/{mid}", **change)
        assert ada.get(f"/manuscripts/{mid}")["status"] == "draft"
        ada.post(f"/manuscripts/{mid}/ready")
    ada.post(f"/manuscripts/{mid}/preprint", 403)


def test_confirm_needs_a_final_text(ada, world):
    mid = _draft(ada, world)
    ada.post(f"/manuscripts/{mid}/authors/sync", manual=[{"user_id": world.a1.id}])
    ada.post(f"/manuscripts/{mid}/authors/confirm", 409)


def test_author_list_rules(client, db, world, ada, make_user):
    mid = _draft(ada, world)
    out, bot = make_user("Out"), make_user("Bot", is_agent=True)
    groups.add_member(db, world.g.id, bot.id)
    db.commit()
    url = f"/manuscripts/{mid}/authors/sync"
    a = world.a1.id
    ada.post(url, 400, manual=[{"user_id": out.id}])
    ada.post(url, 400, manual=[{"user_id": bot.id}])
    ada.post(url, 400, manual=[{"user_id": a}, {"user_id": a}])
    ada.post(url, 400, manual=[{"user_id": a, "roles": ["Emperor"]}])
    ada.post(url, 422, manual=[{"roles": []}])  # used to be a server error
    ada.post(url, 400)  # nothing in the ledger for this one
    # a list chosen by hand wins over the ledger
    rows = ada.post(url, manual=[{"user_id": world.a2.id, "roles": ["Software"]}], ledger_subject_id="paper-1")
    assert [r["user_id"] for r in rows] == [world.a2.id]
    rows = ada.post(url, ledger_subject_id="paper-1")
    assert {r["user_id"] for r in rows} == {world.a1.id, world.a2.id}
    ada.post(url, manual=[{"user_id": a}])
    assert "publishing.author_removed" in [n.kind for n in notes(db, world.a2.id)]


def test_author_who_left_the_group_can_still_confirm_or_step_down(client, db, world, ada, alan):
    mid = _ready(ada, world, world.a1, world.a2)
    groups.remove_member(db, world.g.id, world.a2.id)
    db.commit()
    view = alan.get(f"/manuscripts/{mid}")
    assert view["me"] == {"member": False, "author": True, "orcid_consent": False} and set(view["can"]) == {"step_down", "confirm"}
    assert [m["id"] for m in alan.get("/manuscripts")] == [mid]
    alan.post(f"/manuscripts/{mid}/versions", 404, content="x")
    alan.post(f"/manuscripts/{mid}/authors/confirm")
    alan.post(f"/manuscripts/{mid}/authors/step-down", 204)
    alan.get(f"/manuscripts/{mid}", 404)
    assert "publishing.author_left" in [n.kind for n in notes(db, world.a1.id)]
    assert ada.get(f"/manuscripts/{mid}")["status"] == "draft"


def test_list_says_whose_turn_it_is(ada, alan, world, client):
    mid = _ready(ada, world, world.a1, world.a2)
    row = alan.get("/manuscripts")[0]
    assert row["id"] == mid and row["needs_my_confirmation"] and row["authors"] == ["Ada Lovelace", "Alan Turing"]
    assert row["group_name"] == "Paper group" and row["confirmed"] == 0 and row["version"] == 1
    assert not Api(client, world.m).get(f"/manuscripts?group_id={world.g.id}")[0]["needs_my_confirmation"]


def test_versions_diff_and_download(client, world, ada, make_user):
    mid = _draft(ada, world, title="Größe & Form", format="latex")
    v1 = ada.get(f"/manuscripts/{mid}")["versions"][0]
    assert ada.post(f"/manuscripts/{mid}/versions", 201, content="one\ntwo")["id"] == v1["id"]  # a double click makes no copy
    ada.post(f"/manuscripts/{mid}/versions", 201, content="one\nthree\x00", note="changed a line")
    d = ada.get(f"/manuscripts/{mid}/diff?old=1&new=2")
    assert [(x["op"], x["text"]) for x in d["lines"]] == [("same", "one"), ("del", "two"), ("add", "three")]
    assert d["added"] == d["removed"] == 1
    r = ada.get(f"/manuscripts/{mid}/versions/2/download")
    assert r.content == b"one\nthree" and 'filename="gr-e-form-v2.tex"' in r.headers["content-disposition"]
    ada.get(f"/manuscripts/{mid}/versions/9", 404)
    out = Api(client, make_user("Out"))
    for p in ("versions/1", "versions/1/download", "diff?old=1&new=2", "figures", "badges", "integrity"):
        out.get(f"/manuscripts/{mid}/{p}", 404)


def test_blank_and_oversized_input(ada, world):
    g = world.g.id
    ada.post("/manuscripts", 400, group_id=g, title=" \u200b \x00")
    ada.post("/manuscripts", 400, group_id=g, title="T", keywords=["k"] * 21)
    ada.post("/manuscripts", 422, group_id=g, title="x" * 400)
    mid = _draft(ada, world, keywords=[" a ", ""], references=["", "R"])
    m = ada.get(f"/manuscripts/{mid}")
    assert m["keywords"] == ["a"] and m["references"] == ["R"]
    ada.patch(f"/manuscripts/{mid}", 400, keywords=["k" * 81])
    ada.patch(f"/manuscripts/{mid}", 400, title="  ")
    ada.patch(f"/manuscripts/{mid}", 400, license="none")
    ada.post(f"/manuscripts/{mid}/versions", 400, content=" \n ")


def test_delete_draft(client, db, world, ada, alan):
    mid = _ready(ada, world, world.a1, world.a2)
    m = Api(client, world.m)
    assert "delete" not in m.get(f"/manuscripts/{mid}")["can"]
    m.delete(f"/manuscripts/{mid}", 403)
    alan.delete(f"/manuscripts/{mid}")
    ada.get(f"/manuscripts/{mid}", 404)
    from agora.modules.publishing.models import PubAuthor, PubVersion

    assert db.query(PubVersion).count() == db.query(PubAuthor).count() == 0


def test_posted_paper_is_withdrawn_not_deleted(client, posted, make_user):
    ada, rev = Api(client, posted.a1), Api(client, make_user("Rev"))
    mid = posted.mid
    ada.delete(f"/manuscripts/{mid}", 409)
    ada.patch(f"/manuscripts/{mid}", 409, title="New")
    inv = ada.post(f"/manuscripts/{mid}/invitations", 201, reviewer_id=rev.user.id)
    rev.post(f"/invitations/{inv['id']}/respond", accept=True)
    ada.post(f"/manuscripts/{mid}/withdraw", 400, reason=" ")
    Api(client, posted.m).post(f"/manuscripts/{mid}/withdraw", 403, reason="mistake")
    w = ada.post(f"/manuscripts/{mid}/withdraw", reason="We found an error in table 2.")
    assert w["status"] == "withdrawn" and w["can"] == []
    assert rev.get(f"/invitations/{inv['id']}")["status"] == "withdrawn"
    ada.post(f"/manuscripts/{mid}/withdraw", 409, reason="again")
    for path in ("ready", "close-round", "reopen"):
        ada.post(f"/manuscripts/{mid}/{path}", 409)
    ada.post(f"/manuscripts/{mid}/invitations", 409, reviewer_id=rev.user.id)
    pub = client.get(f"/v1/publishing/public/papers/{mid}").json()
    assert pub["withdrawn"] and "table 2" in pub["withdrawn_reason"] and pub["content"] is None


def test_agents_read_but_never_act(client, db, world, ada, make_user):
    bot = make_user("Bot", is_agent=True)
    groups.add_member(db, world.g.id, bot.id)
    db.commit()
    mid = _draft(ada, world)
    b = Api(client, bot)
    assert b.get(f"/manuscripts/{mid}")["can"] == []
    for path, body in (("versions", {"content": "x"}), ("ready", {}), ("reopen", {}), ("preprint", {}), ("close-round", {}),
                       ("withdraw", {"reason": "x"}), ("authors/step-down", {}), ("invitations", {"reviewer_id": "x"}),
                       ("revision", {"content": "x"}), ("badges/open", {"kind": "open_data", "url": "https://x.org"})):
        b.post(f"/manuscripts/{mid}/{path}", 403, **body)
    b.delete(f"/manuscripts/{mid}", 403)
