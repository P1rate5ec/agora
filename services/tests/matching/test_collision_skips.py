"""The Collision card never shows someone the viewer skipped, blocked (either way) or who may not be reached, and the
weekly run does not pair two people when either skipped the other."""
from __future__ import annotations

from agora.core.ids import utcnow
from agora.modules.matching import collision
from tests.conftest import auth
from tests.matching.fixtures import BIOLOGIST, PHYSICIST
from tests.matching.test_collision import NOW, _users
from tests.matching.test_collision_current_week import _pair


def _card(client, user):
    r = client.get("/v1/matching/collision/current", headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()["collision"]


def test_a_skipped_partner_is_not_shown_as_the_collision(client, db, make_user, world):
    phys, bio = _users(db, make_user, world, [PHYSICIST, BIOLOGIST])
    _pair(db, phys, bio, weeks_ago=0)
    assert _card(client, phys)["user_id"] == bio.id
    assert client.post(f"/v1/matching/suggestions/{bio.id}/skip", headers=auth(phys)).status_code == 200
    assert _card(client, phys) is None
    assert _card(client, bio)["user_id"] == phys.id  # the skipped person is never told
    assert client.delete(f"/v1/matching/suggestions/{bio.id}/skip", headers=auth(phys)).status_code == 200
    assert _card(client, phys)["user_id"] == bio.id  # undo brings it back


def test_an_unreachable_or_blocked_partner_is_not_shown(client, db, make_user, world):
    phys, bio = _users(db, make_user, world, [PHYSICIST, BIOLOGIST])
    _pair(db, phys, bio, weeks_ago=0)
    world.block(bio.id, phys.id)
    assert _card(client, phys) is None
    world.blocks.clear()
    bio.status = "deactivated"
    db.commit()
    assert _card(client, phys) is None


def test_the_weekly_run_does_not_pair_people_who_skipped_each_other(client, db, make_user, world):
    phys, bio = _users(db, make_user, world, [PHYSICIST, BIOLOGIST])
    assert client.post(f"/v1/matching/suggestions/{phys.id}/skip", headers=auth(bio)).status_code == 200
    assert collision.run_weekly_collisions(db, NOW) == []
    assert collision.run_weekly_collisions(db, utcnow()) == []
