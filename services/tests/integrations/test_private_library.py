"""Works from a member's private library are the member's alone; an unknown kind of source counts as private."""
import pytest

from agora.modules.integrations import api, service
from agora.modules.integrations.models import IntegrationWork
from tests.conftest import auth

PRIVATE_SOURCES = ("zotero", "crossref", "google_scholar", "something_new", "")


def _work(db, user, source, ext, title, doi=None, **kw):
    w = IntegrationWork(user_id=user.id, source=source, external_id=ext, title=title, doi=doi, **kw)
    db.add(w)
    db.commit()
    return w


def _papers(client, user, q):
    r = client.get("/v1/search", params={"q": q, "type": "papers"}, headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()["results"]


@pytest.mark.parametrize("source", PRIVATE_SOURCES)
def test_private_work_is_searchable_by_its_owner_only(client, db, make_user, source):
    ann, other = make_user("Ann"), make_user("Other")
    _work(db, ann, source, "p1", "Unpublished kelp draft", abstract="secret kelp numbers")
    assert _papers(client, other, "kelp") == []
    mine = _papers(client, ann, "kelp")
    assert [r["title"] for r in mine] == ["Unpublished kelp draft"] and mine[0]["mine"] is True


@pytest.mark.parametrize("source", ("orcid", "openalex", "arxiv", "semanticscholar", "github"))
def test_public_record_is_searchable_by_others(client, db, make_user, source):
    ann, other = make_user("Ann"), make_user("Other")
    _work(db, ann, source, "p1", "Kelp forest paper")
    assert [r["title"] for r in _papers(client, other, "kelp")] == ["Kelp forest paper"]


def test_works_for_leaves_private_rows_out_unless_the_owner_asks(db, make_user):
    ann = make_user("Ann")
    _work(db, ann, "zotero", "z1", "Private draft")
    _work(db, ann, "openalex", "W1", "Public paper", doi="10.1/p")
    assert [w["title"] for w in api.works_for(db, ann.id)] == ["Public paper"]
    assert {w["title"] for w in api.works_for(db, ann.id, include_private=True)} == {"Private draft", "Public paper"}


def test_a_private_copy_never_adds_to_the_public_record(db, make_user):
    ann = make_user("Ann")
    _work(db, ann, "openalex", "W1", "Paper", doi="10.1/p", abstract="short", topics=[])
    _work(db, ann, "zotero", "z1", "Paper", doi="10.1/p", abstract="my long private reading notes",
          topics=[{"name": "my private tag", "field": ""}])
    (w,) = api.works_for(db, ann.id)
    assert w["abstract"] == "short" and w["topics"] == []


def test_who_holds_a_paper_counts_public_records_only(db, make_user):
    ann, bob = make_user("Ann"), make_user("Bob")
    _work(db, ann, "zotero", "z1", "Paper", doi="10.1/p")
    _work(db, bob, "openalex", "W1", "Paper", doi="10.1/p")
    _work(db, ann, "openalex", "W2", "Other", references=["10.1/q"])
    _work(db, ann, "zotero", "z2", "Third", doi="10.1/r")
    assert api.cited_by_users(db, "10.1/p") == [bob.id]
    assert api.cited_by_users(db, "10.1/r") == []


def test_owner_still_lists_exports_and_deletes_private_works(client, db, make_user):
    ann = make_user("Ann")
    _work(db, ann, "zotero", "z1", "Private draft")
    listed = client.get("/v1/integrations/works", headers=auth(ann)).json()
    assert [w["title"] for w in listed] == ["Private draft"]
    assert [w["title"] for w in api.export_user_data(db, ann.id)["works"]] == ["Private draft"]
    service.delete_all(db, ann.id)
    db.commit()
    assert db.query(IntegrationWork).filter_by(user_id=ann.id).count() == 0
