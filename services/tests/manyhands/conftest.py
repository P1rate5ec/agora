"""Helpers for the Many Hands rule tests."""
from datetime import timedelta

import pytest

from agora.core import groups
from agora.core.ids import utcnow
from agora.modules.manyhands.models import MHStudy
from tests.conftest import auth

SCHEMA = {"fields": {"temp_c": {"type": "number", "min": 0, "max": 100}, "arm": {"type": "enum", "values": ["a", "b"]}}}
ROW = {"temp_c": 50, "arm": "a"}


class Study:
    """A proposer, four labs (groups "Lab D".."Lab A", one signer each) and short calls on one study."""

    def __init__(self, client, db, make_user):
        self.client, self.db, self.make_user = client, db, make_user
        self.prop = make_user("Prop")
        self.labs = []
        for i in range(4):
            u = make_user(f"Rep{i}")
            self.labs.append((u, groups.create_group(db, f"Lab {chr(68 - i)}", u.id)))
        db.commit()
        self.sid = ""
        self.view: dict = {}

    def create(self, **kw):
        body = {"title": "Does X boil at Y", "protocol": "Heat 10 ml to boiling, record.", "data_schema": SCHEMA,
                "deadline": (utcnow() + timedelta(days=5)).isoformat(), "target_labs": 4, **kw}
        r = self.client.post("/v1/manyhands/studies", json=body, headers=auth(self.prop))
        assert r.status_code == 201, r.text
        self.sid = r.json()["id"]
        return self

    def freeze(self, **kw):
        self.create(**kw)
        r = self.post(self.prop, "freeze")
        assert r.status_code == 200, r.text
        self.view = r.json()
        return self

    def url(self, tail=""):
        return f"/v1/manyhands/studies/{self.sid}" + (f"/{tail}" if tail else "")

    def get(self, user, tail=""):
        return self.client.get(self.url(tail), headers=auth(user))

    def post(self, user, tail, body=None):
        return self.client.post(self.url(tail), json=body if body is not None else {}, headers=auth(user))

    def join(self, i=0, user=None, group=None, **extra):
        u, g = self.labs[i]
        body = {"group_id": (group or g).id, "terms_hash": self.view["terms_hash"], "signed_name": "Sig Name", **extra}
        return self.post(user or u, "join", body)

    def submit(self, i=0, rows=None, user=None, deviations=()):
        body = {"data": rows or [ROW], "protocol_version": 1, "deviations": list(deviations)}
        return self.post(user or self.labs[i][0], "submissions", body)

    def signed(self, *which):
        for i in which:
            assert self.join(i).status_code == 201
        return self

    def returned(self, *which, rows=None):
        for i in which:
            r = self.submit(i, rows=rows)
            assert r.status_code == 201, r.text
        return self

    def overdue(self, hours=1):
        self.db.get(MHStudy, self.sid).deadline = utcnow() - timedelta(hours=hours)
        self.db.commit()

    def row(self):
        self.db.expire_all()
        return self.db.get(MHStudy, self.sid)


@pytest.fixture
def study(client, db, make_user):
    return Study(client, db, make_user)
