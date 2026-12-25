"""A stored vector made with other word rules or another model is never compared with one made now; the job rebuilds
it. One discussion the engine cannot read is left out of the suggestions, not the end of them."""
from sqlalchemy import select

from agora.core.embeddings import embed_one, signature
from agora.core.groups import create_group
from agora.modules.feed import classic, deadends, service, vectors
from agora.modules.feed.foryou import prefs
from agora.modules.feed.models import FeedDeadEnd, FeedPost, FeedSignal

OTHER = "another-model:256"


def _post(db, social, author, text="kelp forests and cold currents") -> FeedPost:
    sid = social.post_status(author.mastodon_account_id, text, "public")
    return service.index_status(db, {"status_id": sid, "account_id": author.mastodon_account_id, "text": text,
                                     "visibility": "public"})


def _stale(row, sig: str | None = OTHER) -> list[float]:
    row.embedding, row.embed_sig = embed_one("volcano basalt magma chamber"), sig
    return row.embedding


def test_for_you_does_not_read_a_stale_vector(db, social, make_user, monkeypatch):
    me, ann = make_user("Me"), make_user("Ann")
    row = _post(db, social, ann)
    old = _stale(row)
    db.commit()
    monkeypatch.setattr("agora.modules.matching.api.fingerprint_vector", lambda db, uid: embed_one("kelp"))
    _, got = classic._vectors(db, me, [social.get_status(row.status_id)])
    assert got[row.status_id] != old
    assert got[row.status_id] == embed_one("kelp forests and cold currents")


def test_show_more_and_less_skip_stale_vectors(db, social, make_user):
    me, ann = make_user("Me"), make_user("Ann")
    row = _post(db, social, ann)
    db.add(FeedSignal(user_id=me.id, status_id=row.status_id, author_user_id=ann.id, kind="more"))
    db.commit()
    assert len(prefs.taste(db, me.id, False).more) == 1
    _stale(row, None)
    db.commit()
    assert prefs.taste(db, me.id, False).more == []


def test_dead_end_search_gives_a_stale_row_no_score(db, make_user):
    me = make_user("Me")
    for title in ("kelp transplant failed", "basalt dating failed"):
        deadends.create(db, me.id, title, "", [], "private")
    rows = {r.title: r for r in db.scalars(select(FeedDeadEnd))}
    stale = rows["basalt dating failed"]
    stale.embedding, stale.embed_sig = embed_one("kelp transplant"), OTHER
    db.commit()
    got = deadends.search(db, me.id, "kelp transplant")
    assert [d["title"] for d in got] == ["kelp transplant failed", "basalt dating failed"]
    assert got[1]["score"] == 0.0


def test_an_unmarked_vector_is_rebuilt_under_another_model(db, social, make_user, monkeypatch):
    row = _post(db, social, make_user("Ann"))
    old = _stale(row, None)
    db.commit()
    monkeypatch.setattr(vectors, "signature", lambda: OTHER)
    vectors.reembed_stale(db)
    assert row.embed_sig == OTHER != signature() and row.embedding != old


def test_one_unreadable_discussion_is_skipped(db, social, make_user, monkeypatch):
    me, ann = make_user("Me"), make_user("Ann")
    good = social.post_status(ann.mastodon_account_id, "readable", "public")
    for sid in (good, "gone-wrong"):
        create_group(db, f"Discuss {sid}", ann.id, kind="discuss", meta={"status_id": sid})
    db.commit()
    real = social.get_status

    def flaky(status_id, as_account=None):
        if status_id == "gone-wrong":
            raise RuntimeError("engine error")
        return real(status_id, as_account)

    monkeypatch.setattr(social, "get_status", flaky)
    assert [d["status_id"] for d in service._discussions(db, me, 10)] == [good]
