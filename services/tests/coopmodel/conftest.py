"""A small co-op to test with: three labs, one representative each. `coop.join(1)` and so on go through the real
routes and votes, so every test starts from a state a member could reach."""
from __future__ import annotations

import hashlib

import pytest

from agora.core import groups
from agora.modules.coopmodel import location
from agora.modules.governance import service as govsvc
from tests.conftest import auth

BASE = "/v1/coopmodel"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.fixture(autouse=True)
def _flag_on(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_COOPMODEL", "1")


@pytest.fixture
def fake_place():
    loc = location.FakeTrainingLocation()
    location.set_location(loc)
    yield loc
    location._override = None


class Coop:
    def __init__(self, client, db, make_user, n: int = 3):
        self.client, self.db, self.make_user = client, db, make_user
        self.users = [make_user(f"Rep{i}") for i in range(n)]
        self.groups = [groups.create_group(db, f"Lab{i}", u.id) for i, u in enumerate(self.users)]
        db.commit()
        self.id = ""

    # ---- plain calls
    def post(self, i, path, body=None, code=None):
        self.db.commit()
        who = self.users[i] if isinstance(i, int) else i
        r = self.client.post(BASE + path, json=body or {}, headers=auth(who))
        self.db.expire_all()
        if code is not None:
            assert r.status_code == code, r.text
        return r

    def get(self, i, path, code=200):
        self.db.commit()
        who = self.users[i] if isinstance(i, int) else i
        r = self.client.get(BASE + path, headers=auth(who))
        self.db.expire_all()
        assert r.status_code == code, r.text
        return r.json()

    def found(self, **rulebook):
        self.id = self.post(0, "/coops", {"group_id": self.groups[0].id, "name": "NichePool", "purpose": "pool",
                                          "base_model": "open-7b", "rulebook": rulebook or None}, 201).json()["id"]
        return self

    # ---- votes
    def propose(self, i, action, code=201, **payload):
        r = self.post(i, f"/coops/{self.id}/proposals", {"action": action, "payload": payload})
        assert r.status_code == code, r.text
        return r.json()

    def cast(self, proposal, votes):
        """{user index: choice}. Closes the vote at its deadline when not everybody voted."""
        from datetime import timedelta

        for i, choice in votes.items():
            govsvc.cast_vote(self.db, proposal["id"], self.users[i].id, choice)
        p = govsvc.get_proposal(self.db, proposal["id"])
        if p.status == "open":
            govsvc.close_due_votes(self.db, p.closes_at + timedelta(seconds=1))
        self.db.commit()
        return self.decision(proposal["decision_id"])

    def decision(self, decision_id):
        from agora.modules.coopmodel.models import CMDecision

        self.db.expire_all()
        return self.db.get(CMDecision, decision_id)

    def decide(self, i, action, voters=None, **payload):
        p = self.propose(i, action, **payload)
        d = self.cast(p, {v: "yes" for v in (voters if voters is not None else self.reps())})
        assert d.status == "applied", d.outcome
        return d.result

    def reps(self):
        from agora.modules.coopmodel.access import members

        seated = {m.rep_user_id for m in members(self.db, self.id)}
        return [i for i, u in enumerate(self.users) if u.id in seated]

    # ---- steps
    def join(self, i):
        m = self.post(i, f"/coops/{self.id}/applications", {"group_id": self.groups[i].id}, 201).json()["member_id"]
        self.decide(0, "admit_member", member_id=m)
        return self

    def add_data(self, i, units=100, name=None, check=True):
        name = name or f"data-{i}-{units}"
        c = self.post(i, f"/coops/{self.id}/contributions", {
            "group_id": self.groups[i].id, "name": name, "sha256": sha(name), "weight": units,
            "descriptor": {"rights": "we collected it ourselves"}}, 201).json()
        if check and c["status"] == "pending":
            other = next(j for j in self.reps() if j != i)
            c = self.post(other, f"/contributions/{c['id']}/check", {"accept": True}, 200).json()
        return c

    def round(self, i=0):
        return self.decide(i, "start_round")["round_id"]

    def model(self, name="model", by=0, checker=1):
        """A finished round: `by` records the file, `checker` confirms it."""
        rid = self.round(by)
        out = self.post(by, f"/rounds/{rid}/complete", {"model_sha256": sha(name), "note": "trained on our server"}, 201).json()
        if out["version"] is None:
            out = self.post(checker, f"/rounds/{rid}/confirm", {"model_sha256": sha(name)}, 200).json()
        return out["version"]

    def view(self, i=0):
        return self.get(i, f"/coops/{self.id}")


@pytest.fixture
def coop(client, db, make_user):
    return Coop(client, db, make_user)


@pytest.fixture
def pool(coop, fake_place):
    """Three member groups with 100, 100 and 200 records."""
    coop.found(exit={"notice_days": 0}).join(1).join(2)
    for i, units in enumerate((100, 100, 200)):
        coop.add_data(i, units)
    return coop
