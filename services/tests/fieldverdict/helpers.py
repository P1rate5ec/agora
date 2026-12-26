"""Shared set-up for the Field Verdict tests."""
from __future__ import annotations

from contextlib import contextmanager

from agora.modules.fieldverdict import collecting, runners, service
from agora.modules.fieldverdict.models import FVModel, Matchup
from agora.modules.houseexam.runners import FakeRunner
from tests.conftest import auth

V = "/v1/fieldverdict"
FIELD = "structural biology"


def verify(monkeypatch, *users):
    ids = {u.id for u in users}
    monkeypatch.setattr(service, "verified_fields", lambda db, uid: {FIELD} if uid in ids else set())


def add_model(client, admin, label, vendor, domains=(), **more):
    body = {"label": label, "vendor": vendor, "vendor_domains": list(domains), "provider": f"fake:{label}", "zero_retention": True}
    r = client.post(f"{V}/admin/models", json={**body, **more}, headers=auth(admin, "admin"))
    assert r.status_code == 200, r.text
    return r.json()


def ask(client, user, text="How do you phase this?", **more):
    r = client.post(f"{V}/questions", json={"field": FIELD, "text": text, **more}, headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()["id"]


@contextmanager
def answers(**by_label):
    """Test models that give these answers."""
    for label, text in by_label.items():
        runners.set_runner_override(f"fake:{label}", FakeRunner(default=text))
    try:
        yield
    finally:
        for label in by_label:
            runners.set_runner_override(f"fake:{label}", None)


def collect(db, **by_label):
    with answers(**by_label):
        n = collecting.collect_answers(db, FIELD)
    db.commit()
    return n


def draw(client, user, **params):
    return client.get(f"{V}/fields/{FIELD}/matchup", params=params, headers=auth(user))


def vote(client, user, mid, choice="A"):
    return client.post(f"{V}/matchups/{mid}/vote", json={"choice": choice}, headers=auth(user))


def seed_votes(db, rows):
    """[(judge, left model id, right model id, choice)] straight into the table."""
    for n, (judge, left, right, choice) in enumerate(rows):
        db.add(Matchup(voter_id=judge, field=FIELD, question_id="q", left_answer_id=f"l{n}", right_answer_id=f"r{n}",
                       left_model_id=left, right_model_id=right, choice=choice, status="voted", pair_key=f"{n}"))
    db.commit()


def model_row(db, label, vendor=None, **more):
    m = FVModel(label=label, vendor=vendor or f"{label} Inc", vendor_domains=[], zero_retention=True,
                **{"provider": f"fake:{label}", **more})
    db.add(m)
    db.commit()
    return m
