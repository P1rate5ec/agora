"""Undo for skip and save; skips expire (AGORA_MATCHING_SKIP_DAYS, default 90) and never reach the skipped person."""
from datetime import timedelta

from agora.core.ids import utcnow
from agora.core.models import EventLog
from agora.modules.matching import service
from agora.modules.matching.models import Outcome, Saved
from agora.modules.notifications.models import NotificationItem
from tests.conftest import auth
from tests.matching.test_routes import _setup


def _ids(client, user):
    return [i["user_id"] for i in client.get("/v1/matching/suggestions", headers=auth(user)).json()["items"]]


def test_undo_skip_brings_the_person_back(client, db, make_user, world):
    phys, _bio, econ = _setup(db, make_user, world)
    events_before = db.query(EventLog).count()
    assert client.post(f"/v1/matching/suggestions/{econ.id}/skip", headers=auth(phys)).status_code == 200
    assert econ.id not in _ids(client, phys)
    r = client.delete(f"/v1/matching/suggestions/{econ.id}/skip", headers=auth(phys))
    assert r.status_code == 200 and r.json() == {"ok": True, "skipped": False}
    assert econ.id in _ids(client, phys)
    db.expire_all()
    assert db.query(Outcome).filter_by(user_id=phys.id, kind="skip").count() == 0  # the learner forgets it too
    # idempotent, and nothing about it reaches the skipped person
    assert client.delete(f"/v1/matching/suggestions/{econ.id}/skip", headers=auth(phys)).status_code == 200
    assert db.query(NotificationItem).filter_by(user_id=econ.id).count() == 0
    assert db.query(EventLog).count() == events_before


def test_skips_expire(client, db, make_user, world, monkeypatch):
    phys, _bio, econ = _setup(db, make_user, world)
    client.post(f"/v1/matching/suggestions/{econ.id}/skip", headers=auth(phys))
    row = db.query(Outcome).filter_by(user_id=phys.id, kind="skip").one()
    row.created_at = utcnow() - timedelta(days=91)
    db.commit()
    assert econ.id in _ids(client, phys)
    monkeypatch.setenv("AGORA_MATCHING_SKIP_DAYS", "120")
    assert econ.id not in _ids(client, phys) and service.skip_days() == 120
    monkeypatch.setenv("AGORA_MATCHING_SKIP_DAYS", "nonsense")
    assert service.skip_days() == 90


def test_unsave(client, db, make_user, world):
    phys, bio, _ = _setup(db, make_user, world)
    client.post(f"/v1/matching/suggestions/{bio.id}/save", headers=auth(phys))
    r = client.delete(f"/v1/matching/suggestions/{bio.id}/save", headers=auth(phys))
    assert r.json() == {"ok": True, "saved": False}
    assert client.get("/v1/matching/saved", headers=auth(phys)).json()["items"] == []
    assert bio.id in _ids(client, phys)
    db.expire_all()
    assert db.query(Saved).count() == 0
    assert sorted(o.kind for o in db.query(Outcome).filter_by(user_id=phys.id)) == ["save", "unsave"]
    assert client.delete(f"/v1/matching/suggestions/{bio.id}/save", headers=auth(phys)).status_code == 200


def test_undo_needs_a_human(client, db, make_user, world):
    phys, bio, _ = _setup(db, make_user, world)
    bot = make_user("bot", is_agent=True, owner_user_id=phys.id)
    assert client.delete(f"/v1/matching/suggestions/{bio.id}/skip", headers=auth(bot)).status_code == 403
    assert client.delete(f"/v1/matching/suggestions/{bio.id}/save", headers=auth(bot)).status_code == 403
