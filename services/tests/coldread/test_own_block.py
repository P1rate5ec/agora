"""Author and reader do not know each other: neither may find out by blocking suspects."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from agora.core.ids import utcnow
from agora.modules.coldread import reading
from agora.modules.coldread import service as cr
from agora.modules.coldread.models import CRAssignment, CRReading
from agora.modules.notifications.models import NotificationItem
from tests.coldread.test_coldread import ABS, ANS
from tests.conftest import auth


def _told(db, user, kind):
    db.expire_all()
    return db.query(NotificationItem).filter_by(user_id=user.id, kind=kind).count()


def test_a_reader_who_blocks_a_suspect_still_gets_the_thanks(client, db, make_user):
    author, reader = make_user("Author"), make_user("Reader")
    cr.volunteer(db, reader.id)
    cr.submit(db, author.id, ABS, "T")
    a, t = db.scalars(select(CRAssignment)).one(), utcnow()
    reading.open_read(db, a.id, reader.id, True, now=t)
    reading.answer(db, a.id, reader.id, ANS, now=t + timedelta(seconds=61))
    db.commit()
    client.post(f"/v1/moderation/blocks/{author.id}", headers=auth(reader))
    rid = db.scalars(select(CRReading.id)).one()
    assert client.post(f"/v1/coldread/readings/{rid}/helpful", json={"helpful": True}, headers=auth(author)).status_code == 200
    assert _told(db, reader, "coldread.helpful") == 1


def test_the_number_invited_does_not_change_with_the_authors_block(client, db, make_user):
    author, reader = make_user("Author"), make_user("Reader")
    cr.volunteer(db, reader.id)
    db.commit()
    client.post(f"/v1/moderation/blocks/{reader.id}", headers=auth(author))
    out = client.post("/v1/coldread/submissions", json={"abstract": ABS, "title": "T"}, headers=auth(author)).json()
    assert out["invited"] == out["pending_readers"] == 1
    assert _told(db, reader, "coldread.invited") == 0
    client.delete(f"/v1/moderation/blocks/{reader.id}", headers=auth(author))
    assert reading_list(client, reader) == []
    assert cr.export_user_data(db, reader.id)["reads"] == []


def reading_list(client, user):
    got = client.get("/v1/coldread/me", headers=auth(user)).json()
    return got.get("reads") or got.get("invitations") or []
