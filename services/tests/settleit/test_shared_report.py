"""A Settle It record holds both sides' words: whoever opened it can report it too, and is not blamed for the others'."""
from __future__ import annotations

from sqlalchemy import select

from agora.modules.moderation.models import Report
from tests.conftest import auth

from .test_attack import public, resulted, trio  # noqa: F401


def test_the_opener_can_report_the_record_and_is_not_its_target(client, trio, db, public, make_user):  # noqa: F811
    a, b, lab = trio
    did = resulted(client, a, b, lab)
    for u in (a, b):
        assert client.post(f"/v1/settleit/reports/{did}", json={"details": "names a private person"}, headers=auth(u)).status_code == 201
    targets = {r.reporter_id: r.target_user_id for r in db.scalars(select(Report))}
    assert targets == {a.id: None, b.id: a.id}
