"""Deposits against an archive that can fail, answer late or not be connected at all."""
import httpx
import pytest

from agora.core import sideeffects
from agora.core.config import get_settings
from agora.core.ids import utcnow
from agora.modules.publishing import api, clients, deposits
from agora.modules.publishing.models import PubDeposit
from tests.publishing.helpers import Api, notes


class Archive(clients.FakeZenodo):
    """Behaves like the network client: not `offline`, and it can be told to fail at a step."""

    offline = False

    def __init__(self):
        super().__init__()
        self.fail: dict[str, Exception] = {}
        self.published = 0

    def _maybe(self, step):
        if step in self.fail:
            raise self.fail[step]

    def upload(self, d, name, data):
        self._maybe("upload")
        super().upload(d, name, data)

    def publish(self, d):
        self._maybe("publish")
        self.published += 1
        out = super().publish(d)
        self._maybe("after_publish")  # published, but the answer got lost
        return out


@pytest.fixture
def archive(_fake_clients):
    z = Archive()
    clients.set_clients(zenodo=z, orcid=_fake_clients.orcid, doi=_fake_clients.doi)
    return z


@pytest.fixture
def final(client, world):
    """A manuscript both authors confirmed."""
    ada, alan = Api(client, world.a1), Api(client, world.a2)
    mid = ada.post("/manuscripts", 201, group_id=world.g.id, title="T", abstract="A", content="x")["id"]
    ada.post(f"/manuscripts/{mid}/authors/sync", manual=[{"user_id": world.a1.id}, {"user_id": world.a2.id}])
    ada.post(f"/manuscripts/{mid}/ready")
    for u in (ada, alan):
        u.post(f"/manuscripts/{mid}/authors/confirm")
    world.mid, world.ada, world.alan = mid, ada, alan
    return world


def _retry(db, times=1):
    from datetime import timedelta

    for i in range(times):
        sideeffects.run_pending(db, now=utcnow() + timedelta(days=i + 1))
        db.commit()
    db.expire_all()


def test_real_archive_runs_after_commit(db, final, archive, social):
    r = final.ada.post(f"/manuscripts/{final.mid}/preprint", 201, post_to_feed=False)
    assert r["status"] == "sending" and r["doi"] is None  # never a DOI before the archive gave one
    m = final.ada.get(f"/manuscripts/{final.mid}")
    assert m["status"] == "preprint_posted" and m["deposits"][0]["status"] == "published" and m["doi"]
    assert archive.published == 1 and social.statuses == []
    final.ada.post(f"/manuscripts/{final.mid}/preprint", 409)  # a second click posts nothing
    assert "publishing.preprint_posted" in [n.kind for n in notes(db, final.a2.id)]


def test_lost_answer_never_publishes_twice(db, final, archive):
    archive.fail["after_publish"] = httpx.ReadTimeout("lost")
    final.ada.post(f"/manuscripts/{final.mid}/preprint", 201)
    m = final.ada.get(f"/manuscripts/{final.mid}")
    assert m["deposits"][0]["status"] == "sending" and "try again" in m["deposits"][0]["error"] and m["doi"] is None
    # nothing may change while it is on its way
    assert not {"edit", "add_version", "delete", "reopen"} & set(m["can"])
    final.ada.post(f"/manuscripts/{final.mid}/versions", 409, content="new")
    final.ada.delete(f"/manuscripts/{final.mid}", 409)
    archive.fail.clear()
    _retry(db)
    m = final.ada.get(f"/manuscripts/{final.mid}")
    assert m["deposits"][0]["status"] == "published" and archive.published == 1 and len(archive.depositions) == 1


def test_refusal_is_told_and_can_be_retried(db, final, archive):
    archive.fail["upload"] = clients.ClientError("zenodo", 400, "secret detail from the archive")
    final.ada.post(f"/manuscripts/{final.mid}/preprint", 201)
    d = final.ada.get(f"/manuscripts/{final.mid}")["deposits"][0]
    assert d["status"] == "failed" and "Nothing was posted" in d["error"] and "secret" not in d["error"]
    assert "publishing.deposit_failed" in [n.kind for n in notes(db, final.a1.id)]
    archive.fail.clear()
    again = final.ada.post(f"/manuscripts/{final.mid}/preprint", 201)
    assert again["id"] == d["id"] and len(archive.depositions) == 1  # the same record goes on
    assert final.ada.get(f"/manuscripts/{final.mid}")["status"] == "preprint_posted"


def test_gives_up_after_several_tries(db, final, archive):
    archive.fail["publish"] = clients.ClientError("zenodo", 503, "busy")
    final.ada.post(f"/manuscripts/{final.mid}/preprint", 201)
    _retry(db, deposits.MAX_TRIES)
    d = final.ada.get(f"/manuscripts/{final.mid}")["deposits"][0]
    assert d["status"] == "failed" and archive.published == 0
    final.ada.delete(f"/manuscripts/{final.mid}/deposits/{d['id']}")
    assert final.ada.get(f"/manuscripts/{final.mid}")["deposits"] == []


def test_no_archive_connected_says_so(db, final, monkeypatch):
    """Outside dev and tests an unconfigured service is no service: no made-up DOI anywhere."""
    clients.set_clients()
    monkeypatch.setenv("AGORA_ENV", "staging")
    get_settings.cache_clear()
    assert clients.get_zenodo() is clients.get_doi() is clients.get_orcid() is None
    from agora.modules.publishing.common import get_manuscript

    ms = get_manuscript(db, final.mid)
    with pytest.raises(Exception, match="not connected to Zenodo"):
        deposits.post_preprint(db, ms, final.a1.id)
    assert db.query(PubDeposit).count() == 0
    dep = deposits.post_preprint(db, ms, final.a1.id, "arxiv")
    out = deposits.confirm_external_submission(db, ms, dep["id"], final.a1.id, "arXiv:2612.00001v2")
    assert out["doi"] == "10.48550/arXiv.2612.00001" and not out["is_test"]
    from agora.modules.publishing import doi
    from agora.modules.publishing.models import PubReview

    r = PubReview(invitation_id="i", manuscript_id=ms.id, reviewer_id="r", recommendation="minor", doi_status="none")
    db.add(r)
    db.flush()
    doi.request(db, "review", r)
    assert r.doi is None and r.doi_status == "none" and not doi.available()


@pytest.mark.parametrize("target,text,want", [
    ("arxiv", "https://arxiv.org/abs/2612.00001", "10.48550/arXiv.2612.00001"), ("arxiv", "hep-th/9901001", "10.48550/arXiv.hep-th/9901001"),
    ("biorxiv", "https://doi.org/10.1101/2026.01.01.123456", "10.1101/2026.01.01.123456"),
    ("biorxiv", "arXiv:2612.00001", None), ("arxiv", "nonsense", None), ("medrxiv", "", None),
    ("biorxiv", "10.5072/zenodo.1", None), ("biorxiv", "javascript:alert(1)", None), ("biorxiv", "10.1101/a<b>", None)])
def test_identifiers_are_checked(target, text, want):
    if want is None:
        with pytest.raises(Exception, match="does not look like"):
            deposits.normalise_identifier(target, text)
    else:
        assert deposits.normalise_identifier(target, text) == want


def test_package_is_kept_and_cancelled(final):
    ada, mid = final.ada, final.mid
    first = ada.post(f"/manuscripts/{mid}/preprint", 201, target="arxiv")
    assert ada.post(f"/manuscripts/{mid}/preprint", 201, target="arxiv")["id"] == first["id"]
    assert ada.get(f"/manuscripts/{mid}")["deposits"][0]["package"]["checklist"]
    ada.post(f"/manuscripts/{mid}/deposits/{first['id']}/confirm", 400, identifier="hello")
    ada.delete(f"/manuscripts/{mid}/deposits/{first['id']}")
    ada.post(f"/manuscripts/{mid}/deposits/{first['id']}/confirm", 409, identifier="2612.00001")


def test_only_authors_post_and_new_versions_link_back(client, final, _fake_clients, db):
    ada, alan, mid = final.ada, final.alan, final.mid
    m = Api(client, final.m)
    assert "post" not in m.get(f"/manuscripts/{mid}")["can"]
    m.post(f"/manuscripts/{mid}/preprint", 403)
    first = ada.post(f"/manuscripts/{mid}/preprint", 201)
    assert first["is_test"] and first["status"] == "published"
    ada.post(f"/manuscripts/{mid}/versions", 201, content="y")
    ada.post(f"/manuscripts/{mid}/preprint", 403)  # the new text needs new confirmations
    for u in (ada, alan):
        u.post(f"/manuscripts/{mid}/authors/confirm")
    second = ada.post(f"/manuscripts/{mid}/preprint", 201)
    assert second["doi"] != first["doi"]
    md = list(_fake_clients.zenodo.depositions.values())[-1]["metadata"]
    assert md["related_identifiers"] == [{"identifier": first["doi"], "relation": "isNewVersionOf"}]
    assert ada.get(f"/manuscripts/{mid}")["doi"] == first["doi"]


def test_zenodo_get_deposition_contract():
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.method, req.url.path))
        return httpx.Response(200, json={"id": 7, "submitted": True, "doi": "10.5072/zenodo.7", "links": {"bucket": "https://b"}})

    z = clients.HttpZenodo("tok", transport=httpx.MockTransport(handler))
    assert z.get_deposition("7") == {"id": 7, "bucket": "https://b", "submitted": True, "doi": "10.5072/zenodo.7"}
    assert seen == [("GET", "/api/deposit/depositions/7")]


def test_a_deposit_from_before_a_long_pause_waits_for_the_author(db, final, archive):
    archive.fail["upload"] = httpx.ReadTimeout("down")
    final.ada.post(f"/manuscripts/{final.mid}/preprint", 201)
    db.expire_all()
    dep = db.query(PubDeposit).one()
    assert dep.status == "sending"
    api.on_late_side_effect(db, deposits.KIND, {"deposit_id": dep.id})
    db.commit()
    archive.fail.clear()
    _retry(db)
    assert db.query(PubDeposit).one().status == "failed" and archive.published == 0
    final.ada.post(f"/manuscripts/{final.mid}/preprint", 201)  # "try again" still works
    assert archive.published == 1
