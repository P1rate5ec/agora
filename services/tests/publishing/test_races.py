"""Two people pressing the same button at once (real threads and sessions, so Postgres only)."""
from __future__ import annotations

import os
import threading
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import db as core_db
from agora.modules.publishing import deposits, invitations, manuscripts
from agora.modules.publishing.models import PubDeposit, PubInvitation, PubManuscript, PubVersion
from tests.conftest import auth

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")


def _race(*works: Callable[[Session], Any]) -> list[Any]:
    barrier, out = threading.Barrier(len(works)), []

    def run(work: Callable[[Session], Any]) -> None:
        with core_db.session_factory()() as s:
            try:
                barrier.wait()
                res = work(s)
                s.commit()
            except Exception as exc:  # noqa: BLE001 - collected and asserted on
                s.rollback()
                res = exc
        out.append(res)

    threads = [threading.Thread(target=run, args=(w,)) for w in works]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def _one_wins(out: list[Any]) -> None:
    lost = [o for o in out if isinstance(o, Exception)]
    assert len(lost) == len(out) - 1, out
    assert all(isinstance(o, HTTPException) and o.status_code in (400, 403, 409) for o in lost), out


def test_two_authors_posting_at_once_make_one_deposit(client, db, world, _fake_clients):
    h1, h2 = auth(world.a1), auth(world.a2)
    mid = client.post("/v1/publishing/manuscripts", headers=h1, json={
        "group_id": world.g.id, "title": "A study", "abstract": "We study.", "content": "body", "ledger_subject_id": "paper-1"}).json()["id"]
    assert client.post(f"/v1/publishing/manuscripts/{mid}/authors/sync", headers=h1, json={}).status_code == 200
    assert client.post(f"/v1/publishing/manuscripts/{mid}/ready", headers=h1).status_code == 200
    for h in (h1, h2):
        assert client.post(f"/v1/publishing/manuscripts/{mid}/authors/confirm", headers=h, json={}).status_code == 200
    db.commit()
    _one_wins(_race(*[lambda s, u=u.id: deposits.post_preprint(s, s.get(PubManuscript, mid), u) for u in (world.a1, world.a2)]))
    db.expire_all()
    assert [d.status for d in db.scalars(select(PubDeposit).where(PubDeposit.manuscript_id == mid))] == ["published"]


def test_two_versions_saved_at_once_keep_their_own_numbers(client, db, world):
    mid = client.post("/v1/publishing/manuscripts", headers=auth(world.a1), json={
        "group_id": world.g.id, "title": "A study", "content": "body"}).json()["id"]
    db.commit()
    out = _race(*[lambda s, u=u.id, t=t: manuscripts.add_version(s, mid, u, t) for u, t in ((world.a1, "one"), (world.a2, "two"))])
    assert not [o for o in out if isinstance(o, Exception)], out
    db.expire_all()
    assert sorted(v.number for v in db.scalars(select(PubVersion).where(PubVersion.manuscript_id == mid))) == [1, 2, 3]


def test_two_people_inviting_the_same_reviewer_at_once(db, make_user, posted):
    rev = make_user("Rita Reviewer")
    db.commit()
    out = _race(*[lambda s, u=u.id: invitations.invite(s, s.get(PubManuscript, posted.mid), u, rev.id) for u in (posted.a1, posted.a2)])
    assert all(not isinstance(o, Exception) or isinstance(o, HTTPException) for o in out), out
    db.expire_all()
    rows = db.scalars(select(PubInvitation).where(PubInvitation.manuscript_id == posted.mid)).all()
    assert len([r for r in rows if r.status == "invited"]) == 1


def test_a_title_changed_while_a_package_is_reported_never_becomes_public(client, db, world):
    h1 = auth(world.a1)
    mid = client.post("/v1/publishing/manuscripts", headers=h1, json={
        "group_id": world.g.id, "title": "Approved title", "abstract": "We study.", "content": "body", "ledger_subject_id": "paper-1"}).json()["id"]
    assert client.post(f"/v1/publishing/manuscripts/{mid}/authors/sync", headers=h1, json={}).status_code == 200
    assert client.post(f"/v1/publishing/manuscripts/{mid}/ready", headers=h1).status_code == 200
    for u in (world.a1, world.a2):
        assert client.post(f"/v1/publishing/manuscripts/{mid}/authors/confirm", headers=auth(u), json={}).status_code == 200
    r = client.post(f"/v1/publishing/manuscripts/{mid}/preprint", headers=h1, json={"target": "arxiv"})
    assert r.status_code in (200, 201), r.text
    db.commit()
    dep = db.scalars(select(PubDeposit).where(PubDeposit.manuscript_id == mid)).one()
    dep_id, a1, a2 = dep.id, world.a1.id, world.a2.id
    assert dep.status == "package_prepared"
    db.commit()
    _one_wins(_race(
        lambda s: deposits.confirm_external_submission(s, s.get(PubManuscript, mid), dep_id, a1, "2612.00001"),
        lambda s: manuscripts.update_meta(s, s.get(PubManuscript, mid), a2, title="Nobody approved this")))
    db.expire_all()
    ms, dep = db.get(PubManuscript, mid), db.get(PubDeposit, dep_id)
    assert (dep.status, ms.title) in {("published", "Approved title"), ("cancelled", "Nobody approved this")}
