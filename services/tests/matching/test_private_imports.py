"""A member's private imports (their library, typed DOIs) count for their own matching only: they shape which people
they are shown, and no title, topic or word from them reaches anyone else or changes where others rank them."""
from __future__ import annotations

import json

import pytest

from agora.core.models import User
from agora.modules.integrations.models import IntegrationWork
from agora.modules.matching import api, overlap, service
from agora.modules.matching.fingerprint import get_fingerprint
from tests.matching.fixtures import BIOLOGIST, PHYSICIST

SECRET = "zygomorphic quasicrystal tardigrade anhydrobiosis"


def _private(db, user: User, source: str = "zotero") -> None:
    db.add(IntegrationWork(user_id=user.id, source=source, external_id="p1", doi="10.9/private", title=SECRET,
                           abstract=SECRET, topics=[{"name": "cryptobiosis", "field": "Secretology"}],
                           coauthor_keys=["SECRETKEY"]))
    db.commit()


def _refresh(db, *users):
    for u in users:
        api.refresh_fingerprint(db, u.id)
    db.commit()


def _nothing_shown(text: str) -> None:
    for word in ("zygomorphic", "quasicrystal", "tardigrade", "anhydrobiosis", "cryptobiosis", "secretology", "secretkey"):
        assert word not in text.lower(), word


def test_private_works_shape_only_the_owners_own_matching(db, make_user, world):
    a, b = make_user("Ana"), make_user("Ben")
    world.profiles[a.id] = dict(PHYSICIST)
    world.profiles[b.id] = dict(BIOLOGIST, bio=f"I study {SECRET}")
    _refresh(db, a, b)
    fa = get_fingerprint(db, a.id)
    before_vector, before_b_view = list(fa.vector), api.similarity(db, b.id, a.id)
    own_before = api.fingerprint_vector(db, a.id)

    _private(db, a)
    _refresh(db, a, b)
    fa = get_fingerprint(db, a.id)
    # The owner's side moves towards it (by more than the rounding of Postgres' 32-bit vectors) ...
    assert list(api.fingerprint_vector(db, a.id)) != pytest.approx(list(own_before), abs=1e-6)
    # ... what others are compared with, and every label, does not.
    assert list(fa.vector) == pytest.approx(before_vector, abs=1e-6)
    assert api.similarity(db, b.id, a.id) == pytest.approx(before_b_view, abs=1e-6)
    _nothing_shown(json.dumps([fa.fields, fa.methods, fa.topics, fa.keywords, fa.coauthors]))
    seen_by_b = service.suggestions(db, b.id)
    assert any(item["user_id"] == a.id for item in seen_by_b)
    _nothing_shown(json.dumps(seen_by_b, default=str))
    _nothing_shown(json.dumps(service.suggestions(db, a.id), default=str).replace(SECRET, ""))
    _nothing_shown(json.dumps(overlap.export_for(db, b.id), default=str))
    for basis in (None, "matching"):
        _nothing_shown(json.dumps(api.search_people(db, "biology", viewer_id=b.id, basis=basis), default=str))


def test_private_works_alone_give_the_owner_suggestions_but_no_public_vector(db, make_user, world):
    a, b = make_user("New"), make_user("Ben")
    world.profiles[b.id] = dict(BIOLOGIST, bio=f"I study {SECRET}")
    _private(db, a)
    _refresh(db, a, b)
    fa = get_fingerprint(db, a.id)
    assert fa.vector is None and fa.topics == [] and fa.fields == []
    assert [i["user_id"] for i in service.suggestions(db, a.id)] == [b.id]
    assert all(i["user_id"] != a.id or "tardigrade" not in i["why"] for i in service.suggestions(db, b.id))
    assert api.similarity(db, b.id, a.id) == 0.0
