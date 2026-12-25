"""Shared set-up: a lab, its head, people whose paper with the head was really checked, and somebody who asks."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core.ids import utcnow
from agora.modules.integrations.models import IntegrationWork
from agora.modules.labrefs import cleanup
from agora.modules.labrefs.models import Affiliation, Lab
from tests.conftest import auth

BASE = "/v1/labrefs"
ANSWERS = {"mentoring": 4, "hours": 2, "authorship_fairness": 5, "funding_stability": 3, "would_join_again": "yes"}


def iD(n: int) -> str:
    """A made-up ORCID iD with a correct check digit."""
    digits = f"{n:015d}"
    total = 0
    for ch in digits:
        total = (total + int(ch)) * 2
    check = (12 - total % 11) % 11
    s = digits + ("X" if check == 10 else str(check))
    return "-".join(s[i:i + 4] for i in range(0, 16, 4))


HEAD = iD(1)


def paper(db, user, *orcids, unverified=False, key="W1"):
    db.add(IntegrationWork(user_id=user.id, source="openalex", external_id=key, title="t", unverified=unverified,
                           coauthor_keys=[f"https://orcid.org/{o}" for o in orcids]))
    db.commit()


class World:
    def __init__(self, db, client, make_user, alums=4):
        self.db, self.client, self.make_user = db, client, make_user
        old = utcnow() - timedelta(days=60)
        self.head = make_user("Prof Head", email="head@lab.example", orcid=HEAD, created_at=old)
        self.asker = make_user("Cara Candidate", email="cara@else.example", created_at=old)
        self.lab = self.ok(self.post(self.asker, "/labs", {"name": "Head Lab", "pi_orcid": HEAD, "institution": "Lab University",
                                                           "institution_domain": "lab.example"}), 201)
        self.alums = [self.alum(i) for i in range(alums)]
        self.publish()

    @staticmethod
    def ok(r, status=200):
        assert r.status_code == status, r.text
        return r.json()

    def post(self, user, path, body=None):
        return self.client.post(BASE + path, json=body or {}, headers=auth(user))

    def get(self, user, path):
        return self.client.get(BASE + path, headers=auth(user))

    def claim(self, user, status="former", evidence="coauthorship", **more):
        return self.post(user, f"/labs/{self.lab['id']}/affiliations", {"status": status, "evidence": evidence, **more})

    def alum(self, i, **claim):
        u = self.make_user(f"Alum Real{i}", email=f"alum{i}@now.example", orcid=iD(100 + i), created_at=utcnow() - timedelta(days=60))
        paper(self.db, u, iD(100 + i), HEAD)
        self.ok(self.claim(u, **claim), 201)
        return u

    def publish(self):
        """The weekly yes/no, now."""
        self.db.expire_all()
        self.db.get(Lab, self.lab["id"]).pool_checked_at = None
        self.db.commit()
        cleanup.tick(self.db)
        self.db.commit()

    def later(self, **delta):
        self.db.expire_all()
        cleanup.tick(self.db, utcnow() + timedelta(**delta))
        self.db.commit()

    def ask(self, user=None):
        return self.post(user or self.asker, "/inquiries", {"lab_id": self.lab["id"], "understood": True})

    def accept(self, alum):
        inv = self.ok(self.get(alum, "/inbox"))[0]["invite_id"]
        return self.ok(self.post(alum, f"/invites/{inv}/respond", {"accept": True, "understood": True}))["thread_id"]

    def talk(self, alum=None):
        """(inquiry id, thread id), answered and passed on."""
        alum = alum or self.alums[0]
        inq = self.ok(self.ask(), 201)["id"]
        tid = self.accept(alum)
        self.ok(self.post(alum, f"/threads/{tid}/answers", ANSWERS))
        self.later(days=3)
        return inq, tid

    def drop(self, alum):
        self.db.query(Affiliation).filter_by(user_id=alum.id).delete()
        self.db.commit()


@pytest.fixture(autouse=True)
def _flag(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_LABREFS", "1")


@pytest.fixture
def w(db, client, make_user):
    return World(db, client, make_user)
