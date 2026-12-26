"""The public page and the rule that a DOI must lead somewhere."""
import pytest

from agora.core.config import get_settings
from agora.modules.publishing import clients, doi
from agora.modules.publishing.models import PubReview
from tests.publishing.helpers import Api, invite_and_accept


class Agency(clients.FakeDoi):
    offline = False

    def register(self, kind, metadata):
        out = super().register(kind, metadata)
        return {**out, "doi": f"10.12345/{metadata['suffix']}", "status": "submitted"}


@pytest.fixture
def agency(_fake_clients):
    a = Agency()
    clients.set_clients(zenodo=_fake_clients.zenodo, orcid=_fake_clients.orcid, doi=a)
    return a


def _public(monkeypatch, url="https://app.example.org"):
    monkeypatch.setenv("AGORA_WEB_URL", url)
    get_settings.cache_clear()


def test_unposted_and_unknown_look_the_same(client, world):
    ada = Api(client, world.a1)
    mid = ada.post("/manuscripts", 201, group_id=world.g.id, title="Private", content="x")["id"]
    a = client.get(f"/v1/publishing/public/papers/{mid}")
    b = client.get("/v1/publishing/public/papers/nope")
    assert a.status_code == b.status_code == 404 and a.json() == b.json()


def test_posted_paper_needs_no_sign_in(client, posted):
    p = client.get(f"/v1/publishing/public/papers/{posted.mid}").json()
    assert p["title"] == "A study" and p["content"].startswith("# A study") and p["is_test"]
    assert [a["name"] for a in p["authors"]] == ["Ada Lovelace", "Alan Turing"] and "user_id" not in str(p["authors"])
    assert p["versions"][0]["doi"] == p["doi"]


def test_no_doi_without_a_public_page(client, db, posted, make_user, agency, monkeypatch):
    _public(monkeypatch, "http://localhost:3000")
    ada, rev = Api(client, posted.a1), Api(client, make_user("Rev"))
    iid = invite_and_accept(ada, rev, posted.mid)
    r = rev.post(f"/invitations/{iid}/review", 201, recommendation="minor", summary="ok")
    assert r["doi"] is None and r["doi_status"] == "none"
    ada.post(f"/manuscripts/{posted.mid}/close-round")
    assert agency.registered == []


def test_doi_is_registered_once_the_page_shows_the_review(client, db, posted, make_user, agency, monkeypatch):
    _public(monkeypatch)
    ada, rev = Api(client, posted.a1), Api(client, make_user("Rev"))
    iid = invite_and_accept(ada, rev, posted.mid)
    r = rev.post(f"/invitations/{iid}/review", 201, recommendation="minor", summary="ok")
    assert r["doi"] is None and r["doi_status"] == "pending" and agency.registered == []
    ada.post(f"/manuscripts/{posted.mid}/close-round")
    db.expire_all()
    row = db.get(PubReview, r["id"])
    assert row.doi_status == "submitted" and row.doi == f"10.12345/agora.review.{r['id']}"  # made from the row, not a counter
    assert agency.registered[0]["metadata"]["url"] == f"https://app.example.org/paper/{posted.mid}#review-{r['id']}"


def test_module_must_be_open_to_everyone(monkeypatch):
    from agora.core import release

    _public(monkeypatch)
    monkeypatch.setenv("AGORA_FEATURE_PUBLISHING", "labs")
    release.reload()
    try:
        assert not doi.pages_are_public()
    finally:
        monkeypatch.undo()
        release.reload()
