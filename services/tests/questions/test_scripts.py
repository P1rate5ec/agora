"""Tags, community addresses and similar questions in every script."""
from __future__ import annotations

from urllib.parse import quote

import pytest

from agora.modules.questions import ranking
from agora.modules.questions.listing import words
from agora.modules.questions.service import clean_tags
from tests.conftest import auth
from tests.questions.helpers import BASE, ask, listing, notes, set_fields
from tests.questions.test_communities import C, join, request, review, staff


def test_tags_fold_accents_and_keep_other_scripts():
    assert clean_tags(["Génétique", "genetique", "遗传学", "генетика", "आनुवंशिकी"]) == [
        "genetique", "遗传学", "генетика", "आनुवंशिकी"]
    assert clean_tags(["C++", "c#", "Node.js", "RNA seq", "Йод"]) == ["c++", "c#", "node.js", "rna-seq", "йод"]
    assert clean_tags(["Straße"]) == ["strasse"]
    assert clean_tags(["  ++ ok\u200b", "!!!", "👍"]) == ["++-ok"]


@pytest.mark.parametrize("old", ["g-n-tique", "c++", "a--b", "crispr-cas9", "r.", "#x"])
def test_stored_tags_stay_as_they_are(old):
    assert clean_tags([old]) == [old]


def test_field_slugs():
    assert ranking.slug("Marine Biology") == "marine-biology"
    assert ranking.slug("Génétique humaine") == "genetique-humaine"
    assert ranking.slug("遗传学") == "遗传学"
    assert ranking.slug("Молекулярная биология") == "молекулярная-биология"


def test_tag_and_field_filters(client, db, make_user):
    u = make_user()
    q = ask(client, u, fields=["Génétique"], tags=["Épigénétique", "表观遗传"])
    assert q["tags"] == ["epigenetique", "表观遗传"]
    for params in ({"tag": "epigenetique"}, {"tag": "Épigénétique"}, {"tag": "表观遗传"},
                   {"field": "genetique"}, {"field": "Génétique"}, {"field": "g-n-tique"}):
        assert [x["id"] for x in listing(client, u, **params)] == [q["id"]], params
    set_fields(db, u, ["genetique"])
    assert [x["id"] for x in listing(client, u, scope="home")] == [q["id"]]


@pytest.mark.parametrize("address", ["遗传学", "化学", "генетика", "आनुवंशिकी"])
def test_community_address_in_another_script(client, db, make_user, address):
    owner, mod = make_user("Owner"), staff(make_user)
    assert request(client, owner, address)["slug"] == address
    review(client, mod, quote(address))
    path = f"{C}/{quote(address)}"
    assert client.get(path, headers=auth(owner)).json()["slug"] == address
    other = make_user()
    assert join(client, other, quote(address))["slug"] == address
    q = ask(client, other, community=address)
    assert q["community"]["slug"] == address
    assert [x["id"] for x in listing(client, other, community=address)] == [q["id"]]
    urls = [n.data["url"] for n in notes(db, owner) if n.data.get("url", "").startswith("/questions?c=")]
    assert urls and all(u == f"/questions?c={quote(address)}" for u in urls)


def test_community_addresses_cannot_collide(client, db, make_user):
    a, b = make_user(), make_user()
    assert request(client, a, "Génétique")["slug"] == "genetique"
    request(client, b, "genetique", expect=409)
    request(client, b, "génétique", expect=409)
    assert client.get(f"{C}/{quote('Génétique')}", headers=auth(a)).json()["slug"] == "genetique"
    request(client, a, "coco")
    request(client, b, "сосо", expect=409)  # Cyrillic letters that look like the Latin ones


@pytest.mark.parametrize("bad", ["аgora", "kеlp-lab", "kelp\u200blab", "-遗传", "遗--传学", "kelp lab", "a.b", "аdmin",
                                 "👍👍👍", "\u0301abc"])
def test_community_addresses_refused(client, make_user, bad):
    request(client, make_user(), bad, expect=400)


def test_words_use_the_shared_rules():
    assert words("How does the kelp grow?") == ["kelp", "grow"]
    assert "आनुवंशिकी" in words("आनुवंशिकी क्या है")
    assert "遗传" in words("表观遗传学如何影响衰老")


@pytest.mark.parametrize(("first", "draft"), [
    ("表观遗传学如何影响衰老过程", "表观遗传与衰老的关系"),
    ("आनुवंशिकी और बुढ़ापे का संबंध", "बुढ़ापे में आनुवंशिकी की भूमिका"),
    ("พันธุศาสตร์ของการแก่ชรา", "การแก่ชราและพันธุศาสตร์"),
    ("La génétique du vieillissement", "genetique et vieillissement"),
    ("genetique du vieillissement", "Génétique, vieillissement"),
    ("Replicating studies of c# memory", "replicated study c# memory"),
])
def test_similar_questions(client, make_user, first, draft):
    u = make_user()
    q = ask(client, u, title=first)
    r = client.get(f"{BASE}/similar", params={"title": draft}, headers=auth(u))
    assert r.status_code == 200, r.text
    body = r.json()
    items = body["items"] if isinstance(body, dict) else body
    assert [x["id"] for x in items] == [q["id"]]


def test_list_search_still_finds_words_as_written(client, make_user):
    u = make_user()
    q = ask(client, u, title="表观遗传学如何影响衰老过程")
    assert [x["id"] for x in listing(client, u, q="遗传")] == [q["id"]]
