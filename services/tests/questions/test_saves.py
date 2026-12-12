"""Saving a question is private: only the saver sees it, nothing is counted, nobody is told, export and erasure."""
from __future__ import annotations

from agora.core.models import EventLog
from agora.modules.notifications.models import NotificationItem
from agora.modules.questions import api
from agora.modules.questions.models import QuestionSave
from tests.conftest import auth
from tests.questions.helpers import BASE, ask, get, listing


def test_save_is_private_and_listed_for_the_saver(client, db, make_user):
    author, reader = make_user("Author"), make_user("Reader")
    q = ask(client, author)
    events = db.query(EventLog).count()
    r = client.put(f"{BASE}/{q['id']}/save", json={"on": True}, headers=auth(reader))
    assert r.status_code == 200 and r.json() == {"question_id": q["id"], "saved": True}
    assert get(client, reader, q["id"])["saved"] is True
    seen_by_author = get(client, author, q["id"])
    assert seen_by_author["saved"] is False and "save_count" not in str(seen_by_author)
    assert [x["id"] for x in listing(client, reader, scope="saved")] == [q["id"]]
    assert listing(client, author, scope="saved") == []
    assert db.query(EventLog).count() == events  # nothing published that could reveal who saved
    assert db.query(NotificationItem).filter_by(user_id=author.id).count() == 0
    client.put(f"{BASE}/{q['id']}/save", json={"on": False}, headers=auth(reader))
    assert listing(client, reader, scope="saved") == [] and get(client, reader, q["id"])["saved"] is False


def test_cannot_save_what_you_cannot_see(client, db, make_user):
    author, reader = make_user("Author"), make_user("Reader")
    q = ask(client, author)
    from agora.modules.moderation import service as moderation

    moderation.block(db, author.id, reader.id)
    db.commit()
    assert client.put(f"{BASE}/{q['id']}/save", json={"on": True}, headers=auth(reader)).status_code == 404
    bot = make_user("bot", is_agent=True, owner_user_id=reader.id)
    assert client.put(f"{BASE}/{q['id']}/save", json={"on": True}, headers=auth(bot)).status_code == 403


def test_saves_in_export_and_erased(client, db, make_user):
    author, reader = make_user("Author"), make_user("Reader")
    q = ask(client, author)
    client.put(f"{BASE}/{q['id']}/save", json={"on": True}, headers=auth(reader))
    assert api.export_user_data(db, reader.id)["saved"] == [q["id"]]
    assert api.export_user_data(db, author.id)["saved"] == []
    api.delete_user_data(db, reader.id)
    db.commit()
    assert db.query(QuestionSave).count() == 0
