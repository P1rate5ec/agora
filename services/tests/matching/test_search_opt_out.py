"""The "appear in search" setting holds for the one text lookup every caller goes through."""
import pytest

from agora.modules.account import api as account_api
from agora.modules.account import lifecycle
from agora.modules.matching import api, service
from tests.matching.fixtures import BIOLOGIST, PHYSICIST

Q = "light-sheet microscopy"


@pytest.fixture
def pair(db, make_user, world):
    a, b = make_user("Ada"), make_user("Ben")
    for u, prof in ((a, PHYSICIST), (b, BIOLOGIST)):
        world.profiles[u.id] = prof
        api.refresh_fingerprint(db, u.id)
    return a, b


def found(db, **kw):
    return {h["user_id"] for h in api.search_people(db, Q, **kw)}


def test_opted_out_member_is_found_by_no_text_lookup(db, pair):
    a, b = pair
    modes = [{}, {"viewer_id": a.id}, {"viewer_id": a.id, "basis": "matching"}, {"viewer_id": a.id, "basis": "public"}]
    assert all(b.id in found(db, **m) for m in modes)
    lifecycle.update_privacy(db, b.id, {"appear_in_search": False})
    assert all(b.id not in found(db, **m) for m in modes)
    assert a.id in found(db)
    lifecycle.update_privacy(db, b.id, {"appear_in_search": True})
    assert all(b.id in found(db, **m) for m in modes)


def test_unreadable_setting_finds_nobody(db, pair, monkeypatch):
    def boom(*_a):
        raise RuntimeError("down")

    monkeypatch.setattr(account_api, "hidden_from_search_ids", boom)
    assert found(db) == set()
    monkeypatch.delattr(account_api, "hidden_from_search_ids")
    assert found(db) == set()


def test_discover_suggestions_are_unchanged(db, pair):
    a, b = pair
    before = [s["user_id"] for s in service.suggestions(db, a.id)]
    lifecycle.update_privacy(db, b.id, {"appear_in_search": False})
    assert [s["user_id"] for s in service.suggestions(db, a.id)] == before == [b.id]
