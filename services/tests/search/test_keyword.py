"""Keyword search: words in any order, accents, ranking; typo tolerance and indexes where Postgres offers them."""
import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import text

from agora.core import db as core_db
from agora.core import groups
from agora.modules.feed.models import FeedPost
from agora.modules.integrations.models import IntegrationWork
from agora.modules.moderation import service as mod_service
from agora.modules.profile.models import Profile
from agora.modules.search.text import fold, query_words, word_in
from tests.conftest import auth

MIGRATION = Path(__file__).parents[2] / "migrations" / "versions" / "981d4291d57e_search_keyword_indexes.py"


def _search(client, user, q, kind):
    r = client.get("/v1/search", params={"q": q, "type": kind}, headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()["results"]


def _migration():
    spec = importlib.util.spec_from_file_location("search_migration", MIGRATION)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run(step: str) -> None:
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    engine = core_db.get_engine()
    with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        getattr(_migration(), step)()


@pytest.fixture
def indexed(db):
    """On Postgres, the search migration applied for this test (tables come from the models there). No-op on SQLite."""
    _run("upgrade")
    yield core_db.get_engine().dialect.name == "postgresql"
    db.commit()  # an open transaction would block dropping the indexes
    _run("downgrade")


def _paper(db, user, ext, title, **kw):
    db.add(IntegrationWork(user_id=user.id, source="openalex", external_id=ext, title=title, **kw))


def test_words_and_folding():
    assert fold("Écologie Forestière, Łódź") == "ecologie forestiere, lodz"
    assert fold("Йод が") == "йод が"  # marks that make another letter stay
    assert query_words("  protein-folding,  (kelp) ") == ["protein", "folding", "kelp"]
    assert query_words("!!!") == ["!!!"]
    assert query_words("li !") == ["li !"] and query_words("a . .") == ["a . ."]  # never broader than three letters
    assert word_in("protien", "protein folding", typos=True) and not word_in("protien", "protein folding")
    assert not word_in("kelp", "a long help page", typos=False)


def test_words_in_any_order_accents_and_title_first(client, db, make_user, indexed):
    me, ann = make_user("Me"), make_user("Ann")
    _paper(db, ann, "W1", "Soil notes", abstract="A forest study with kelp as a control")
    _paper(db, ann, "W2", "Kelp forest dynamics")
    _paper(db, ann, "W3", "Écologie forestière à Montréal")
    _paper(db, ann, "W4", "Kelp only")
    db.commit()
    assert [r["title"] for r in _search(client, me, "forest kelp", "papers")] == ["Kelp forest dynamics", "Soil notes"]
    assert [r["title"] for r in _search(client, me, "ecologie montreal", "papers")] == ["Écologie forestière à Montréal"]
    assert _search(client, me, "ÉCOLOGIE", "papers")[0]["title"].startswith("Écologie")
    assert _search(client, me, "100%_kelp", "papers") == []  # wildcards stay literal


def test_people_and_groups_by_words_and_accents(client, db, make_user, indexed):
    me, eloise = make_user("Me"), make_user("Éloïse Dubois")
    db.add(Profile(user_id=eloise.id, display_name="Éloïse Dubois", topics=["écologie forestière"],
                   visibility={"topics": "public"}))
    groups.create_group(db, "Forêt boréale", me.id)
    db.commit()
    assert [r["id"] for r in _search(client, me, "eloise dubois", "people")] == [eloise.id]
    assert [r["id"] for r in _search(client, me, "forestiere ecologie", "people")] == [eloise.id]
    assert [r["title"] for r in _search(client, me, "boreale foret", "groups")] == ["Forêt boréale"]


def test_an_undiscoverable_name_is_matched_by_whole_words_only(client, db, make_user, indexed):
    me, hidden = make_user("Me"), make_user("Ada Lovelace")
    db.add(Profile(user_id=hidden.id, display_name="Ada Lovelace", topics=["engines"],
                   visibility={f: "private" for f in ("bio", "fields", "methods", "topics", "open_questions", "goals")}))
    db.commit()
    for q in ("lovelac", "lovleace", "Lovelase", "ada lov", "engines", "ada engines"):
        assert _search(client, me, q, "people") == [], q
    assert [r["id"] for r in _search(client, me, "lovelace ada", "people")] == [hidden.id]


def test_punctuation_does_not_shorten_a_query(client, db, make_user):
    me, ann = make_user("Me"), make_user("Ann Lindgren")
    db.add(Profile(user_id=ann.id, display_name="Ann Lindgren", topics=["linguistics"], visibility={"topics": "public"}))
    db.commit()
    for q in ("li !", "l . .", "li, li"):
        assert _search(client, me, q, "people") == [], q


def test_typos_on_postgres(client, db, make_user, social, indexed):
    if not indexed:
        pytest.skip("typo matching needs Postgres with pg_trgm")
    me, ann, bad = make_user("Me"), make_user("Ann Kowalski"), make_user("Bad")
    db.add(Profile(user_id=ann.id, display_name="Ann Kowalski", topics=["protein folding"],
                   visibility={"topics": "public"}))
    _paper(db, ann, "W1", "Protein folding in cold water")
    _paper(db, bad, "W2", "Protein folding by a blocked one")
    db.add(IntegrationWork(user_id=ann.id, source="zotero", external_id="z", title="Protein folding private draft"))
    db.add(FeedPost(status_id="s1", account_id=ann.mastodon_account_id, user_id=ann.id, text="Protein folding today"))
    db.add(FeedPost(status_id="s2", account_id=ann.mastodon_account_id, user_id=ann.id, text="Protein folding dm",
                    visibility="direct"))
    groups.create_group(db, "Protein folding lab", me.id)
    mod_service.block(db, me.id, bad.id)
    db.commit()
    q = "protien foldng"
    assert [r["title"] for r in _search(client, me, q, "papers")] == ["Protein folding in cold water"]
    assert [r["id"] for r in _search(client, me, q, "posts")] == ["s1"]
    assert [r["title"] for r in _search(client, me, q, "groups")] == ["Protein folding lab"]
    assert [r["id"] for r in _search(client, me, q, "people")] == [ann.id]
    assert [r["id"] for r in _search(client, me, "kowalsky", "people")] == [ann.id]
    assert _search(client, me, "quantum gravity", "papers") == []


def test_searched_text_is_indexed_on_postgres(client, db, make_user, indexed):
    """The query must spell each indexed expression the way the migration does, or the index is never used."""
    if not indexed:
        pytest.skip("indexes are Postgres only")
    from sqlalchemy import select

    from agora.core.models import Group, User
    from agora.modules.search.keyword import Query, as_text, joined

    query = Query(db, "protein folding")
    w, g, p = IntegrationWork, Group, Profile
    docs = {
        "ix_users_search_trgm": (User.id, User.display_name),
        "ix_groups_search_trgm": (g.id, joined(g.name, g.description)),
        "ix_feed_posts_search_trgm": (FeedPost.id, FeedPost.text),
        "ix_integrations_works_search_trgm": (w.id, joined(w.title, w.abstract)),
        "ix_profile_profiles_search_trgm": (p.id, joined(
            p.display_name, p.bio, as_text(p.topics), as_text(p.fields), as_text(p.methods),
            as_text(p.open_questions), as_text(p.goals))),
    }
    db.execute(text("SET LOCAL enable_seqscan = off"))
    for index, (col, doc) in docs.items():
        sql = select(col).where(query.matches(doc)).compile(db.get_bind(), compile_kwargs={"literal_binds": True})
        plan = "\n".join(r[0] for r in db.connection().exec_driver_sql(f"EXPLAIN {sql}"))
        assert index in plan, f"{index}:\n{plan}"
