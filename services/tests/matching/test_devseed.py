"""Test-only seeding of a synthetic community (matching/devseed.py): determinism, safety gates, --remove, and the
network ranker's behaviour for the seeded viewer through the real route."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from agora.modules.integrations.models import IntegrationConnection, IntegrationWork
from agora.modules.matching import devseed, devseed_data, network
from agora.modules.matching.models import Fingerprint
from agora.modules.profile.models import Profile
from tests.conftest import auth


@pytest.fixture
def allowed(monkeypatch, tmp_path):
    monkeypatch.setenv("AGORA_ALLOW_DEV_SEED", "1")
    return tmp_path / "state.json"


def _accounts(make_user, n=6):
    users = [make_user(f"Seed {i}", email=f"e2e-77-m{i}@example.org") for i in range(n)]
    return users, [u.email.split("@")[0] for u in users]


def _state(db, users):
    ids = [u.id for u in users]
    return {
        "orcid": {u.id: u.orcid for u in users},
        "profiles": sorted(r.user_id for r in db.execute(select(Profile).where(Profile.user_id.in_(ids))).scalars()),
        "works": db.query(IntegrationWork).filter(IntegrationWork.user_id.in_(ids)).count(),
        "conns": db.query(IntegrationConnection).filter(IntegrationConnection.user_id.in_(ids)).count(),
        "fps": db.query(Fingerprint).filter(Fingerprint.user_id.in_(ids)).count(),
    }


def test_community_is_deterministic_and_synthetic():
    a, b = devseed_data.build(7), devseed_data.build(7)
    assert a == b
    assert [m.role for m in a][:6] == list(devseed_data.ROLES)
    keys = {k for m in a for w in m.works for k in w["coauthor_keys"]}
    assert all(k.startswith((devseed_data.KEY_PREFIX, devseed_data.ORCID_PREFIX)) for k in keys)
    from agora.modules.integrations import ids
    assert all(ids.normalise_orcid(m.orcid) == m.orcid for m in a)
    with pytest.raises(ValueError):
        devseed_data.build(4)


def test_refuses_without_the_flags(db, make_user, monkeypatch, tmp_path):
    _, names = _accounts(make_user)
    monkeypatch.delenv("AGORA_ALLOW_DEV_SEED", raising=False)
    with pytest.raises(devseed.SeedRefused):
        devseed.apply(db, names, tmp_path / "s.json", dry_run=True)
    monkeypatch.setenv("AGORA_ALLOW_DEV_SEED", "1")
    monkeypatch.setattr(devseed, "get_settings", lambda: SimpleNamespace(is_production=True))
    monkeypatch.delenv("AGORA_TEST_DEPLOYMENT", raising=False)
    with pytest.raises(devseed.SeedRefused, match="production"):
        devseed.apply(db, names, tmp_path / "s.json")
    monkeypatch.setenv("AGORA_TEST_DEPLOYMENT", "1")
    assert len(devseed.apply(db, names, tmp_path / "s.json", dry_run=True)) == 6


def test_refuses_unmarked_or_used_accounts_and_dry_run_writes_nothing(db, make_user, allowed):
    users, names = _accounts(make_user)
    before = _state(db, users)
    out = devseed.apply(db, names, allowed, dry_run=True)
    assert out[0]["role"] == "viewer" and _state(db, users) == before and not allowed.exists()
    plain = make_user("Plain", email="someone@example.org")
    with pytest.raises(devseed.SeedRefused, match="not marked"):
        devseed.apply(db, [*names[:5], "someone"], allowed)
    assert plain.id and _state(db, users) == before
    users[2].orcid = "0000-0002-1825-0097"
    with pytest.raises(devseed.SeedRefused, match="ORCID"):
        devseed.apply(db, names, allowed)


def test_module_is_not_a_route(client):
    assert not hasattr(devseed, "router")
    assert not [r for r in client.app.routes if "devseed" in getattr(r, "path", "") + str(getattr(r, "endpoint", ""))]


def test_remove_restores_previous_state(db, make_user, allowed):
    from agora.modules.profile import service as profile
    from agora.modules.profile.schemas import ProfileIn

    users, names = _accounts(make_user)
    profile.apply(db, users[0].id, ProfileIn(bio="my own bio", fields=["Chemistry"]))
    db.commit()
    before = _state(db, users)
    mine = profile.get_row(db, users[0].id)
    old = (mine.bio, list(mine.fields), dict(mine.visibility))
    devseed.apply(db, names, allowed)
    db.commit()
    seeded = _state(db, users)
    assert seeded["works"] > 0 and seeded["conns"] == 6 and all(seeded["orcid"].values())
    devseed.apply(db, names, allowed)  # idempotent
    db.commit()
    assert _state(db, users) == seeded
    devseed.remove(db, names, allowed)
    db.commit()
    db.expire_all()
    after = _state(db, users)
    assert after["orcid"] == before["orcid"] and after["profiles"] == before["profiles"]
    assert after["works"] == 0 and after["conns"] == 0 and after["fps"] == before["fps"]
    row = profile.get_row(db, users[0].id)
    assert (row.bio, list(row.fields), dict(row.visibility)) == old


def _suggest(client, viewer, limit=10):
    r = client.get(f"/v1/matching/suggestions?limit={limit}", headers=auth(viewer))
    assert r.status_code == 200
    return r.json()["items"]


def test_network_ranker_shows_the_designed_behaviour(db, client, make_user, allowed, monkeypatch):
    users, names = _accounts(make_user)
    devseed.apply(db, names, allowed)
    db.commit()
    viewer, colleague, bridge, text, unrelated, weak = users
    monkeypatch.setenv(network.MODE_ENV, "network")
    items = _suggest(client, viewer)
    shelf = {i["user_id"]: i["shelf"] for i in items}
    order = [i["user_id"] for i in items]
    assert shelf[colleague.id] == "known_colleague" and order.index(colleague.id) == len(order) - 1  # (a) set aside
    assert next(u for u, s in shelf.items() if s == "periphery_contact") == bridge.id  # (b) top of the network shelf
    assert shelf[bridge.id] == "periphery_contact" and shelf[weak.id] == "periphery_contact"
    assert order.index(bridge.id) < order.index(weak.id)
    assert shelf[text.id] == "same_shelf" and shelf[unrelated.id] == "same_shelf"  # (c)
    assert order.index(text.id) < order.index(unrelated.id)  # (d) unrelated is low
    why = next(i["why"] for i in items if i["user_id"] == bridge.id)
    assert "2 co-authors" in why
    assert viewer.id not in order


def test_classic_ranker_still_works_on_the_seeded_community(db, client, make_user, allowed, monkeypatch):
    users, names = _accounts(make_user)
    devseed.apply(db, names, allowed)
    db.commit()
    monkeypatch.delenv(network.MODE_ENV, raising=False)
    items = _suggest(client, users[0])
    assert items and all("shelf" not in i for i in items)
    assert {i["user_id"] for i in items} <= {u.id for u in users[1:]}


def _quota(db, users):
    from agora.modules.integrations.models import SyncQuota

    return {q.user_id: q.syncs for q in db.query(SyncQuota).filter(SyncQuota.user_id.in_([u.id for u in users]))}


def test_remove_needs_no_state_file_and_clears_what_the_seed_produced(db, make_user, monkeypatch):
    """The snapshot lives in the database: a new container (no temp file) can undo the seed. Remove also gives back
    the syncs the seed counted and drops Collisions of seeded accounts made since, with their notifications."""
    from agora.modules.matching import collision
    from agora.modules.matching.models import Collision, DevSeedState
    from agora.modules.notifications.models import NotificationItem

    monkeypatch.setenv("AGORA_ALLOW_DEV_SEED", "1")
    users, names = _accounts(make_user)
    outsider = make_user("Outsider")
    before = _state(db, users)
    devseed.apply(db, names)
    db.commit()
    assert db.query(DevSeedState).count() == 6 and set(_quota(db, users).values()) == {1}
    old = collision.Collision(pair_key=collision.pair_key(outsider.id, users[1].id), user_a=outsider.id,
                              user_b=users[1].id, week="2020-W01", bridge="x", score=0.1,
                              created_at=devseed.utcnow().replace(year=2020))
    db.add(old)
    for u in users:
        collision.set_opt_in(db, u.id, True)
    db.commit()
    made = collision.run_weekly_collisions(db, devseed.utcnow())
    db.commit()
    assert made, "setup: the seeded community produces a Collision"
    seeded_ids = {u.id for u in users}
    assert db.query(NotificationItem).filter(NotificationItem.kind == "matching.collision",
                                             NotificationItem.user_id.in_(seeded_ids)).count() >= 2

    assert devseed.remove(db) and not devseed.remove(db)  # nothing left the second time
    db.commit()
    db.expire_all()
    after = _state(db, users)
    assert after["works"] == 0 and after["conns"] == 0 and after["orcid"] == before["orcid"]
    assert db.query(DevSeedState).count() == 0 and _quota(db, users) == {}
    left = db.query(Collision).all()
    assert [c.pair_key for c in left] == [old.pair_key]  # older than the seed: not the seed's doing, kept
    assert db.query(NotificationItem).filter(NotificationItem.kind == "matching.collision").count() == 0


def test_a_legacy_state_file_is_imported(db, make_user, allowed):
    import json

    from agora.modules.matching.models import DevSeedState

    users, names = _accounts(make_user)
    allowed.write_text(json.dumps({users[0].id: devseed._snapshot(db, users[0])}))
    devseed.apply(db, names)  # seeds and snapshots the others in the database
    db.commit()
    db.query(DevSeedState).filter(DevSeedState.user_id == users[0].id).delete()
    db.commit()
    assert sorted(devseed.remove(db, None, allowed)) == sorted(u.id for u in users)
    db.commit()
    assert _state(db, users)["works"] == 0 and db.query(DevSeedState).count() == 0
