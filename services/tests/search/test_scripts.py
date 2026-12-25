"""Accents, Indian and Thai names, and two-character Chinese, Japanese and Korean queries."""
import pytest

from agora.core import groups
from agora.modules.profile.models import Profile
from agora.modules.search.text import contains, title_score
from tests.conftest import auth
from tests.search.test_keyword import indexed  # noqa: F401 - on Postgres, the search indexes and folding

pytestmark = pytest.mark.usefixtures("indexed")


def _search(client, user, q, kind="all"):
    r = client.get("/v1/search", params={"q": q, "type": kind}, headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()["results"]


def _person(db, make_user, name, **profile):
    u = make_user(name)
    db.add(Profile(user_id=u.id, display_name=name, **profile))
    db.commit()
    return u


def test_accents_fold_both_ways():
    assert contains("La génétique", "genetique") and contains("La genetique", "génétique")
    assert title_score("Génétique", "genetique") == 1.0


@pytest.mark.parametrize(("name", "query"), [
    ("José García", "jose garcia"), ("Jose Garcia", "José"),
    ("प्रिया शर्मा", "शर्मा"), ("प्रिया शर्मा", "प्रिया"), ("สมชาย ใจดี", "ใจดี"), ("สมชาย ใจดี", "สมชาย"),
])
def test_names_without_a_visible_profile_are_found_by_whole_words(client, db, make_user, name, query):
    me = make_user("Me")
    u = _person(db, make_user, name)
    assert [r["id"] for r in _search(client, me, query, "people")] == [u.id]


@pytest.mark.parametrize(("name", "piece"), [("प्रिया शर्मा", "शर्म"), ("สมชาย ใจดี", "สมช")])
def test_a_piece_of_a_hidden_name_finds_nobody(client, db, make_user, name, piece):
    me = make_user("Me")
    _person(db, make_user, name)
    assert _search(client, me, piece, "people") == []


@pytest.mark.parametrize(("title", "query"), [("遗传研究小组", "遗传"), ("がん研究", "がん"), ("유전 연구", "유전")])
def test_two_character_cjk_queries_search_everything(client, db, make_user, title, query):
    me = make_user("Me")
    g = groups.create_group(db, name=title, creator_id=me.id)
    db.commit()
    assert g.id in [r["id"] for r in _search(client, me, query)]
    assert g.id in [r["id"] for r in _search(client, me, query, "groups")]


@pytest.mark.parametrize("query", ["ab", "li", "é!", "遗", "a遗", "आन"])
def test_other_short_queries_keep_the_minimum(client, db, make_user, query):
    me = make_user("Me")
    groups.create_group(db, name="ab li é! 遗 a遗 आनुवंशिकी", creator_id=me.id)
    db.commit()
    assert _search(client, me, query, "groups") == []


def test_two_character_words_are_all_required(client, db, make_user):
    me = make_user("Me")
    g = groups.create_group(db, name="遗传和癌症", creator_id=me.id)
    groups.create_group(db, name="遗传学", creator_id=me.id)
    db.commit()
    assert [r["id"] for r in _search(client, me, "癌症 遗传", "groups")] == [g.id]


def test_two_character_name_inside_a_hidden_name_finds_nobody(client, db, make_user):
    me = make_user("Me")
    _person(db, make_user, "王小明")
    assert _search(client, me, "小明", "people") == []
