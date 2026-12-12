"""Review 2 finding 5: `/suggestions` left out the partner of the member's latest Collision row of ANY age, so an old
Collision partner was never suggested again. Only the partner the Collision card shows now (this ISO week) is left out,
and the card shows only this week's Collision."""
from __future__ import annotations

from datetime import timedelta

from agora.core.ids import utcnow
from agora.modules.matching import collision
from tests.conftest import auth
from tests.matching.test_routes import _setup


def _pair(db, a, b, weeks_ago: int) -> None:
    at = utcnow() - timedelta(weeks=weeks_ago)
    db.add(collision.Collision(pair_key=collision.pair_key(a.id, b.id), user_a=a.id, user_b=b.id,
                               week=collision.week_of(at), bridge="x", score=0.5, created_at=at))
    db.commit()


def _suggested(client, user) -> list[str]:
    return [i["user_id"] for i in client.get("/v1/matching/suggestions", headers=auth(user)).json()["items"]]


def test_an_old_collision_partner_is_suggested_again(client, db, make_user, world):
    phys, bio, _econ = _setup(db, make_user, world)
    _pair(db, phys, bio, weeks_ago=3)
    assert bio.id in _suggested(client, phys)
    assert phys.id in _suggested(client, bio)
    cur = client.get("/v1/matching/collision/current", headers=auth(phys)).json()
    assert cur["collision"] is None  # last month's Collision is not "of the week" any more


def test_this_weeks_partner_is_left_out_and_shown_in_the_card(client, db, make_user, world):
    phys, bio, econ = _setup(db, make_user, world)
    _pair(db, phys, econ, weeks_ago=2)
    _pair(db, phys, bio, weeks_ago=0)
    ids = _suggested(client, phys)
    assert bio.id not in ids and econ.id in ids
    cur = client.get("/v1/matching/collision/current", headers=auth(phys)).json()
    assert cur["collision"]["user_id"] == bio.id
