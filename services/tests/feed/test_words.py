"""Texts without words, and vectors made with older word rules."""
import json
import math

import pytest

from agora.core.embeddings import embed_one
from agora.modules.feed import api, deadends, service
from agora.modules.feed.models import FeedDeadEnd, FeedPost
from tests.conftest import auth


def _index(db, user, sid, text, visibility="public") -> FeedPost:
    row = service.index_status(db, {"status_id": sid, "account_id": user.mastodon_account_id, "text": text,
                                    "visibility": visibility})
    db.commit()
    return row


def test_emoji_only_text_stores_no_vector(db, make_user):
    u = make_user()
    assert _index(db, u, "s1", "🎉🎉 !!!").embedding is None
    assert _index(db, u, "s2", "kelp grows").embedding is not None
    row = deadends.create(db, u.id, "💥", "", [], "public")
    assert row.embedding is None


def test_search_without_a_word_is_empty_and_valid_json(client, db, make_user):
    u = make_user()
    deadends.create(db, u.id, "Kelp bleached", "in tanks", [], "public")
    old = deadends.create(db, u.id, "💥", "", [], "public")
    old.embedding = [0.0] * 256  # as stored before
    db.commit()
    r = client.get("/v1/feed/dead-ends", params={"q": "!!!"}, headers=auth(u))
    assert r.status_code == 200 and json.loads(r.text) in ([], {"items": []})
    r = client.get("/v1/feed/dead-ends", params={"q": "kelp"}, headers=auth(u))
    assert r.status_code == 200 and "NaN" not in r.text
    hits = deadends.search(db, u.id, "kelp")
    assert hits and all(math.isfinite(h["score"]) for h in hits)


def test_job_reembeds_older_vectors_once_in_batches(db, make_user, monkeypatch):
    u = make_user()
    zero = [0.0] * 256
    ru = _index(db, u, "ru", "Генетика старения дрожжей")
    emoji = _index(db, u, "emoji", "🎉")
    plain = _index(db, u, "en", "kelp grows")
    hidden = _index(db, u, "fo", "Генетика только для друзей", "private")
    dead = deadends.create(db, u.id, "Неудача с дрожжами", "", [], "public")
    for row in (ru, emoji, plain, dead):  # as made before the word rules and the signature column
        row.embedding, row.embed_sig = zero, None
    plain.embedding = embed_one("kelp grows")
    hidden.embed_sig = None
    db.commit()
    seen = []
    while (n := api.reembed_stale(db, limit=2)["checked"]):
        assert n <= 2
        seen.append(n)
        db.commit()
        assert len(seen) < 10
    assert sum(seen) == 4
    db.expire_all()
    assert db.get(FeedPost, ru.id).embedding == pytest.approx(embed_one("Генетика старения дрожжей"))
    assert db.get(FeedPost, emoji.id).embedding is None
    assert db.get(FeedPost, plain.id).embedding == pytest.approx(embed_one("kelp grows"))
    assert db.get(FeedPost, hidden.id).embedding is None
    assert db.get(FeedDeadEnd, dead.id).embedding != zero
    assert api.reembed_stale(db)["checked"] == 0
    assert any(job[1] is api.reembed_stale for job in api.PERIODIC_JOBS)
