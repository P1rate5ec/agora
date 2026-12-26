"""Shared by the anomaly tests: an example result, two wordings of it, and the passing of time."""
from datetime import timedelta

from sqlalchemy import update

from agora.core.ids import utcnow
from agora.core.models import User
from agora.modules.anomaly import api
from agora.modules.anomaly.models import AnomalyEntry
from tests.conftest import auth

BASE = {"system": "HEK293 cell line", "method": "western blot", "quantity": "phospho-ERK band intensity",
        "conditions": "37 C, serum starved 24 h, MEK inhibitor", "expected": "band decreases after inhibitor",
        "observed": "band doubled in intensity after the inhibitor treatment", "magnitude": "2x", "direction": "up",
        "free_text": "private note"}
REWORDED = {**BASE, "system": "human embryonic kidney 293 cells", "method": "immunoblot", "quantity": "pERK signal",
            "observed": "adding the inhibitor made pERK about twice as strong", "magnitude": "twofold", "free_text": "other note"}


def log(client, user, **kw):
    return client.post("/v1/anomaly/entries", json={**BASE, **kw}, headers=auth(user))


def days_pass(db):
    """Accounts are established and every entry has waited long enough."""
    past = utcnow() - timedelta(days=60)
    db.execute(update(User).values(created_at=past))
    db.execute(update(AnomalyEntry).values(match_after=utcnow() - timedelta(minutes=1)))
    db.commit()
    db.expire_all()


def run_job(db, now=None):
    n = api.find_matches(db, now)
    db.commit()
    return n


def pair(client, db, a, b):
    """Two people log the same oddity and the job finds it. Returns the match id."""
    assert log(client, a).status_code == 201
    assert log(client, b, **REWORDED).status_code == 201
    days_pass(db)
    assert run_job(db) == 1
    return matches(client, a)[0]["match_id"]


def matches(client, user):
    r = client.get("/v1/anomaly/matches", headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()


def answer(client, user, mid, yes=True):
    return client.post(f"/v1/anomaly/matches/{mid}/consent", json={"consent": yes}, headers=auth(user))


def share(client, user, mid, yes=True):
    return client.post(f"/v1/anomaly/matches/{mid}/share-name", json={"share": yes}, headers=auth(user))
