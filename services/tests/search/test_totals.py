"""`totals` per type: not capped by the per-type limit, but people stay bucketed ("20+") so counts cannot enumerate."""
from __future__ import annotations

import pytest

from agora.core.groups import create_group
from agora.modules.search import limits
from tests.conftest import auth


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


def _public(db, g):
    g.meta = {**(g.meta or {}), "visibility": "public"}


def test_totals_exceed_the_per_type_limit_for_groups(client, db, make_user):
    me, owner = make_user("Me"), make_user("Owner")
    for n in range(8):
        _public(db, create_group(db, f"Kelp study {n}", owner.id, []))
    db.commit()
    body = client.get("/v1/search", params={"q": "kelp"}, headers=auth(me)).json()
    assert body["counts"]["groups"] == 5 and len([r for r in body["results"] if r["type"] == "groups"]) == 5
    assert body["totals"]["groups"] == {"count": 8, "more": False}


def test_people_totals_are_bucketed(client, db, make_user):
    me = make_user("Me")
    for n in range(25):
        make_user(f"Zora Kelpwright {n}")
    body = client.get("/v1/search", params={"q": "kelpwright", "type": "people", "limit": 3}, headers=auth(me)).json()
    assert len(body["results"]) == 3
    assert body["totals"]["people"] == {"count": 20, "more": True}  # "20+", never the real 25
    few = client.get("/v1/search", params={"q": "zora kelpwright 1", "type": "people"}, headers=auth(me)).json()
    assert few["totals"]["people"]["more"] is False
