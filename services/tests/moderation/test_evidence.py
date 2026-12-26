"""Evidence kept before a deletion (moderation/evidence.py): only for serious open reports, sealed, logged, temporary."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, text

from agora.core.crypto import is_sealed
from agora.core.ids import utcnow
from agora.modules.account import api as account
from agora.modules.moderation import api, evidence, service, settings
from agora.modules.moderation.models import AuditLog, Evidence, Report
from agora.modules.staffaudit.models import StaffAccess
from tests.conftest import auth

SECRET = "I will hurt you tomorrow at the lab"
WHY = {"reason": "Police request, file 12"}


@pytest.fixture(autouse=True)
def switched_on(monkeypatch):
    monkeypatch.setenv("AGORA_EVIDENCE_HOLD", "on")


@pytest.fixture
def world(db, make_user, social):
    class W:
        author, reporter, mod = make_user("Author", email="author@example.org"), make_user("Reporter"), make_user("Mod")
        admin = make_user("Admin", is_admin=True)
        post = social.post_status(author.mastodon_account_id, SECRET)

        def report(self, reason="violence", **kw) -> Report:
            rep = service.create_report(db, self.reporter.id, kw.pop("kind", "feed_status"), kw.pop("target_id", self.post), reason,
                                        "please look", **kw)
            db.commit()
            return rep

        def remove(self, client, rep, **body):
            return client.post(f"/v1/moderation/queue/{rep.id}/resolve", json={"action": "remove_content", **body},
                               headers=auth(self.mod, "moderator"))
    return W()


def rows(db) -> list[Evidence]:
    db.expire_all()
    return list(db.scalars(select(Evidence)))


def read(client, who, row, role="admin", json=None):
    return client.post(f"/v1/moderation/evidence/{row.id}/read", json=json or WHY, headers=auth(who, role))


def test_a_copy_is_kept_before_the_content_goes(client, db, world, social):
    rep = world.report()
    assert world.remove(client, rep).status_code == 200 and not social.get_status(world.post)
    row, = rows(db)
    assert row.trigger == "content_removed" and row.item_state == "kept" and row.user_id == world.author.id
    # Sealed in the table: neither the text, the e-mail nor the reporter can be read there.
    raw = db.execute(text("SELECT * FROM moderation_evidence")).one()
    assert is_sealed(row.sealed) and not any(s in str(raw) for s in (SECRET, "author@example.org", world.reporter.id))
    out = read(client, world.admin, row).json()
    assert out["record"]["item"]["text"] == SECRET and out["record"]["account"]["email"] == "author@example.org"
    assert world.reporter.id not in str(out)


@pytest.mark.parametrize("reason", ["spam", "harassment", "sexual", "other"])
def test_nothing_is_kept_for_other_reasons(client, db, world, reason):
    assert world.remove(client, world.report(reason)).status_code == 200 and rows(db) == []


def test_other_outcomes_and_the_off_switch_keep_nothing(client, db, world, monkeypatch):
    client.post(f"/v1/moderation/queue/{world.report().id}/resolve", json={"action": "warn"}, headers=auth(world.mod, "moderator"))
    assert rows(db) == []
    monkeypatch.setenv("AGORA_EVIDENCE_HOLD", "off")
    world.remove(client, world.report())
    account.delete_account(db, world.author.id)
    db.commit()
    assert rows(db) == []


@pytest.mark.parametrize(("value", "on"), [(None, False), ("", False), ("off", False), ("onn", False), ("on", True), ("1", True)])
def test_keeping_evidence_is_off_unless_switched_on(monkeypatch, value, on):
    monkeypatch.delenv("AGORA_EVIDENCE_HOLD")
    if value is not None:
        monkeypatch.setenv("AGORA_EVIDENCE_HOLD", value)
    assert settings.evidence_on() is on


def test_removing_through_another_report_keeps_it_too(client, db, world):
    serious = world.report()
    spam = service.create_report(db, None, "feed_status", world.post, "spam", target_user_id=world.author.id, source="auto")
    db.commit()
    assert world.remove(client, spam).status_code == 200
    assert [r.report_id for r in rows(db)] == [serious.id]


def test_an_engine_that_does_not_answer(client, db, world, social, monkeypatch):
    rep = world.report()

    def down(*_a, **_k):
        raise RuntimeError("down")

    monkeypatch.setattr(social, "get_status", down)
    r = world.remove(client, rep)
    assert r.status_code == 409 and "nothing was removed" in r.json()["detail"]
    assert rows(db) == [] and not social.called("delete_status") and db.get(Report, rep.id).status == "open"
    assert world.remove(client, rep, without_copy=True).status_code == 200
    assert rows(db)[0].item_state == "unreachable" and social.called("delete_status")


def test_account_erasure_with_an_open_serious_report(client, db, world):
    world.report()
    other = service.create_report(db, world.reporter.id, "user", world.author.id, "minor", "asks ages")
    world.report("spam")
    db.commit()
    account.delete_account(db, world.author.id)
    db.commit()
    kept = {r.report_id: r for r in rows(db)}
    assert len(kept) == 2 and other.id in kept and {r.trigger for r in kept.values()} == {"account_erased"}
    record = evidence.read(db, kept[other.id].id, world.admin.id, "x" * 10)["record"]
    assert record["account"]["email"] == "author@example.org"
    db.refresh(world.author)
    assert world.author.status == "deleted" and world.author.email is None  # the erasure itself is untouched


def test_erasure_after_the_report_is_closed_keeps_nothing(client, db, world):
    rep = world.report()
    client.post(f"/v1/moderation/queue/{rep.id}/resolve", json={"action": "dismiss"}, headers=auth(world.mod, "moderator"))
    account.delete_account(db, world.author.id)
    db.commit()
    assert rows(db) == []


def test_an_engine_outage_never_stops_an_erasure(db, world, social, monkeypatch):
    world.report()
    monkeypatch.setattr(social, "get_status", lambda *a, **k: 1 / 0)
    assert account.delete_account(db, world.author.id)
    db.commit()
    assert rows(db)[0].item_state == "unreachable"


def test_a_false_claim_about_a_chat_message_keeps_nothing_about_the_named_member(db, world, make_user, chat):
    writer, named = make_user("Writer"), make_user("Named")
    chat.get_message = lambda mid: {"id": mid, "sender_id": writer.zulip_user_id, "content": SECRET, "timestamp": 1}
    world.report(kind="chat_message", target_id="77", target_user_id=named.id)
    account.delete_account(db, named.id)
    db.commit()
    assert rows(db) == []
    world.report(kind="chat_message", target_id="77", target_user_id=writer.id)
    account.delete_account(db, writer.id)
    db.commit()
    assert [r.user_id for r in rows(db)] == [writer.id]


def test_chat_message_read_through_the_cursor_call(chat):
    asked = []

    def after(anchor, limit):
        asked.append((anchor, limit))
        return [{"id": 77, "sender_id": 5, "content": "x", "timestamp": 1}]

    chat.messages_after = after
    assert evidence._chat_message("77")["sender"] == "5" and asked == [("76", 1)]
    assert evidence._chat_message("76") == {"state": "not_supported"}  # it answered with the next message, not this one


def test_member_deletes_their_own_reported_post(db, world):
    assert api.before_delete(db, "feed_status", world.post) == 0 and rows(db) == []  # no report, nothing is read or kept
    world.report()
    assert api.before_delete(db, "feed_status", world.post) == 1 and api.before_delete(db, "feed_status", world.post) == 0
    db.commit()
    assert [r.trigger for r in rows(db)] == ["member_deleted"]


def test_a_moderator_can_mark_a_report_as_serious(client, db, world, make_user):
    rep = world.report("sexual")
    path = f"/v1/moderation/queue/{rep.id}/keep"
    assert client.post(path, json=WHY, headers=auth(world.reporter)).status_code == 403
    assert client.post(path, json=WHY, headers=auth(world.reporter, "moderator")).status_code == 403  # their own report
    assert client.post(path, json=WHY, headers=auth(world.author, "moderator")).status_code == 403  # about themselves
    assert client.post(path, json={"reason": "x"}, headers=auth(world.mod, "moderator")).status_code == 422
    r = client.post(path, json=WHY, headers=auth(world.mod, "moderator"))
    assert r.status_code == 201 and SECRET not in r.text and "sealed" not in r.json()
    assert client.post(path, json=WHY, headers=auth(world.mod, "moderator")).status_code == 409
    done = world.report("spam")
    world.remove(client, done)
    assert client.post(f"/v1/moderation/queue/{done.id}/keep", json=WHY, headers=auth(world.mod, "moderator")).status_code == 409


def test_only_an_admin_with_a_reason_reads_it_and_every_read_is_logged(client, db, world, make_user):
    world.remove(client, world.report())
    row, = rows(db)
    bot = make_user("Bot", is_agent=True)
    for who, role in ((world.mod, "moderator"), (world.reporter, ""), (bot, "admin")):
        assert read(client, who, row, role).status_code == 403
        assert client.get("/v1/moderation/evidence", headers=auth(who, role)).status_code == 403
    assert read(client, world.admin, row, json={"reason": "hm"}).status_code == 422
    assert not db.scalars(select(AuditLog).where(AuditLog.action == "evidence.read")).all()
    for _ in range(2):
        assert read(client, world.admin, row).status_code == 200
    log = db.scalars(select(AuditLog).where(AuditLog.action == "evidence.read")).all()
    assert len(log) == 2 and log[0].actor_id == world.admin.id and log[0].detail["reason"] == WHY["reason"]
    assert len(db.scalars(select(StaffAccess).where(StaffAccess.action == "moderation.evidence_read")).all()) == 2
    listed = client.get("/v1/moderation/evidence", headers=auth(world.admin, "admin"))
    assert listed.json()[0]["id"] == row.id and SECRET not in listed.text
    assert client.get("/v1/moderation/audit", headers=auth(world.mod, "moderator")).text.count(SECRET) == 0


def test_two_person_reading_when_break_glass_asks_for_it(client, db, world, monkeypatch):
    world.remove(client, world.report())
    row, = rows(db)
    monkeypatch.setenv("AGORA_STAFF_TWO_PERSON", "1")
    assert read(client, world.admin, row).status_code == 403


def test_an_admin_cannot_open_evidence_about_themselves(client, db, world):
    rep = service.create_report(db, world.reporter.id, "user", world.admin.id, "minor")
    evidence.keep_for_report(db, rep.id, world.mod.id, "looks serious to me")
    db.commit()
    assert read(client, world.admin, rows(db)[0]).status_code == 403


def test_it_deletes_itself_and_can_only_be_kept_longer(client, db, world):
    world.remove(client, world.report())
    row, = rows(db)

    def extend(days, role="admin", who=world.admin):
        return client.post(f"/v1/moderation/evidence/{row.id}/extend", json={"days": days, **WHY}, headers=auth(who, role)).status_code

    assert extend(5) == 400  # earlier than now planned
    assert extend(60, "moderator", world.mod) == 403 and extend(400) == 422
    assert extend(60) == 200
    db.refresh(row)
    row.created_at -= timedelta(days=100)
    db.commit()
    assert extend(300) == 400  # never past a year in total
    assert api.purge_evidence(db, now=utcnow() + timedelta(days=40)) == {"deleted": 0}
    assert api.purge_evidence(db, now=utcnow() + timedelta(days=61)) == {"deleted": 1}
    db.commit()
    assert rows(db) == [] and read(client, world.admin, row).status_code == 404
    assert db.scalars(select(AuditLog).where(AuditLog.action == "evidence.deleted")).one().actor_id == "system"


def test_an_expired_record_is_closed_even_before_the_job_runs(client, db, world):
    world.remove(client, world.report())
    row, = rows(db)
    row.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert read(client, world.admin, row).status_code == 404
    assert client.get("/v1/moderation/evidence", headers=auth(world.admin, "admin")).json() == []


def test_a_forum_question_is_kept_with_its_text(db, world):
    from agora.modules.questions.models import Question

    q = Question(author_id=world.author.id, title="T", body=SECRET)
    db.add(q)
    db.flush()
    rep = service.create_report(db, world.reporter.id, "question", q.id, "violence")
    row = evidence.on_removal(db, rep, world.mod.id)
    assert row is not None and evidence._unseal(row)["item"]["text"] == SECRET
