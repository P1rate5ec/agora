"""The picture check and the evidence copy where members really upload and delete: avatars, feed, questions, chat filter;
and what the member's own access list says meanwhile."""
from __future__ import annotations

import io
import logging
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from agora.core.ids import utcnow
from agora.modules.chatfilter import service as chatfilter
from agora.modules.feed import media
from agora.modules.moderation import api, evidence, imagescan, service
from agora.modules.moderation.models import Evidence, Report
from agora.modules.questions.models import Question
from tests.conftest import auth
from tests.questions.helpers import answer, ask

SECRET = "I will hurt you tomorrow at the lab"
WHY = {"reason": "Police request, file 12"}


def picture(color: tuple[int, int, int] = (200, 80, 120)) -> bytes:
    out = io.BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "SecretCam"
    Image.new("RGB", (64, 48), color).save(out, "JPEG", exif=exif)
    return out.getvalue()


UPLOADS = {
    "avatar": lambda c, u, data: c.post("/v1/avatars/me/photo", files={"file": ("a.jpg", data, "image/jpeg")}, headers=auth(u)),
    "feed": lambda c, u, data: c.post("/v1/feed/media", files={"file": ("a.jpg", data, "image/jpeg")}, data={"alt": "a card"},
                                      headers=auth(u))}


@pytest.fixture(autouse=True)
def evidence_on(monkeypatch):
    monkeypatch.setenv("AGORA_EVIDENCE_HOLD", "on")


@pytest.fixture
def scanner(monkeypatch):
    fake = imagescan.FakeImageScanner(known=(picture(),))
    imagescan.set_scanner(fake)
    monkeypatch.setenv("AGORA_IMAGE_SCAN", "arachnid")
    yield fake
    imagescan.set_scanner(None)


def rows(db) -> list[Evidence]:
    db.expire_all()
    return list(db.scalars(select(Evidence).order_by(Evidence.created_at)))


def report(db, by, kind, target_id, reason="violence") -> Report:
    rep = service.create_report(db, by.id, kind, target_id, reason)
    db.commit()
    return rep


# ---- uploads
@pytest.mark.parametrize("surface", UPLOADS)
def test_an_upload_is_checked_with_its_original_bytes_before_it_is_stored(client, db, make_user, social, scanner, surface):
    u, other = make_user(), make_user()
    r = UPLOADS[surface](client, u, picture())  # only the bytes as uploaded match, not the cleaned copy
    assert r.status_code == 400 and r.json()["detail"] == imagescan.REFUSED and scanner.calls == 1
    assert client.get("/v1/avatars/me", headers=auth(u)).json()["has_photo"] is False and not social.called("upload_media")
    held, = rows(db)
    assert held.user_id == u.id and evidence._unseal(held)["item"]["surface"] == surface
    assert UPLOADS[surface](client, other, picture((1, 2, 3))).status_code in (200, 201) and scanner.calls == 2


@pytest.mark.parametrize("surface", UPLOADS)
def test_an_upload_while_the_check_is_down_or_off(client, make_user, social, scanner, monkeypatch, surface):
    u = make_user()
    scanner.down = True
    r = UPLOADS[surface](client, u, picture((1, 2, 3)))
    assert r.status_code == 503 and r.headers["Retry-After"] and not social.called("upload_media")
    calls = scanner.calls
    monkeypatch.setenv("AGORA_IMAGE_SCAN", "off")
    assert UPLOADS[surface](client, u, picture()).status_code in (200, 201) and scanner.calls == calls


def test_what_is_not_a_picture_is_never_sent_to_the_service(client, make_user, scanner):
    u = make_user()
    assert [up(client, u, b"not a picture").status_code for up in UPLOADS.values()] == [400, 400] and scanner.calls == 0


def test_feed_pictures_are_checked_off_the_event_loop(client, make_user, scanner, monkeypatch):
    import asyncio

    def seen(*_a):
        with pytest.raises(RuntimeError):
            asyncio.get_running_loop()

    monkeypatch.setattr(api, "check_image", seen)
    assert [up(client, make_user(), picture()).status_code for up in UPLOADS.values()] == [200, 201]


def test_media_upload_without_a_check_still_works(social, make_user):
    assert media.upload(social, make_user().mastodon_account_id, picture(), "a card")["id"]


@pytest.mark.parametrize(("value", "lines"), [("arachnid", 1), ("off", 0), ("", 0)])
def test_the_start_says_what_the_picture_check_does_not_cover(monkeypatch, caplog, value, lines):
    from agora.main import create_app

    monkeypatch.setenv("AGORA_IMAGE_SCAN", value)
    with caplog.at_level(logging.WARNING), TestClient(create_app()):
        pass
    said = [r.getMessage() for r in caplog.records if r.name == "agora.moderation.imagescan"]
    assert len(said) == lines and all("figures" in s and "chat" in s for s in said)


# ---- a member deletes what was reported
def delete_reported(client, db, author, reporter, social, what, reason="violence"):
    if what == "feed_status":
        target = social.post_status(author.mastodon_account_id, SECRET)
        path = f"/v1/feed/posts/{target}"
    elif what == "question":
        target = ask(client, author, body=SECRET)["id"]
        path = f"/v1/questions/{target}"
    else:
        target = answer(client, author, ask(client, reporter)["id"], SECRET)["post_id"]
        path = f"/v1/questions/posts/{target}"
    if reason:
        report(db, reporter, what, target, reason)
    return client.delete(path, headers=auth(author))


KINDS = ("feed_status", "question", "question_post")


@pytest.mark.parametrize("what", KINDS)
def test_a_copy_is_kept_when_the_author_deletes_it(client, db, make_user, social, what):
    author, reporter = make_user("Author"), make_user("Reporter")
    assert delete_reported(client, db, author, reporter, social, what).status_code in (200, 204)
    row, = rows(db)
    assert (row.trigger, row.item_state, row.user_id) == ("member_deleted", "kept", author.id)
    assert evidence._unseal(row)["item"]["text"] == SECRET


@pytest.mark.parametrize("what", KINDS)
def test_nothing_is_kept_without_a_serious_report_or_while_switched_off(client, db, make_user, social, monkeypatch, what):
    author, reporter = make_user("Author"), make_user("Reporter")
    for reason in (None, "spam"):
        assert delete_reported(client, db, author, reporter, social, what, reason).status_code in (200, 204)
    monkeypatch.delenv("AGORA_EVIDENCE_HOLD")  # off is the default
    assert delete_reported(client, db, author, reporter, social, what).status_code in (200, 204)
    assert rows(db) == []


@pytest.mark.parametrize("what", KINDS)
@pytest.mark.parametrize("broken", [(evidence, "store"), (evidence, "before_delete"), (api, "before_delete")])
def test_a_member_can_always_delete(client, db, make_user, social, monkeypatch, what, broken):
    author, reporter = make_user("Author"), make_user("Reporter")
    monkeypatch.setattr(*broken, lambda *a, **k: 1 / 0)
    assert delete_reported(client, db, author, reporter, social, what).status_code in (200, 204)
    assert rows(db) == [] and not any(s["text"] == SECRET for s in social.statuses) and db.scalar(
        select(Question.id).where(Question.body == SECRET)) is None


def test_a_database_error_while_keeping_a_copy_does_not_undo_the_deletion(client, db, make_user, social, monkeypatch):
    author, reporter = make_user("Author"), make_user("Reporter")

    def broken(session, rep, *_a, **_k):
        session.add(Evidence(report_id=rep.id, target_kind="x", target_id="x", trigger="x", item_state="x", sealed=None,
                             expires_at=utcnow()))
        session.flush()

    monkeypatch.setattr(evidence, "store", broken)
    assert delete_reported(client, db, author, reporter, social, "question").status_code == 204
    assert rows(db) == [] and not db.scalars(select(Question)).all()


def test_answers_that_go_with_a_question_are_kept_too(client, db, make_user):
    author, reporter = make_user("Author"), make_user("Reporter")
    qid = ask(client, author)["id"]
    own = answer(client, author, qid, SECRET)["post_id"]
    report(db, reporter, "question_post", own)
    assert client.delete(f"/v1/questions/{qid}", headers=auth(author)).status_code == 204
    row, = rows(db)
    assert row.target_id == own and evidence._unseal(row)["item"]["text"] == SECRET


def test_a_hidden_chat_message_is_kept_with_its_sender(db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    adult, teen = make_user("Adult"), make_user("Teen", adult_confirmed=False, age_checked=True)
    text = "add me on whatsapp, my number is +1 555 123 4567"
    message = {"message_id": "901", "user_id": adult.id, "sender_zulip_id": adult.zulip_user_id, "is_dm": True, "text": text,
               "timestamp": 1700000000, "recipient_user_ids": [teen.id]}
    assert chatfilter.screen(db, message)
    db.commit()
    rep = db.scalars(select(Report)).one()
    assert (rep.source, rep.reason, rep.target_user_id, rep.reporter_id) == ("system", "minor", adult.id, None)
    row, = rows(db)
    record = evidence._unseal(row)
    assert row.trigger == "auto_hidden" and row.item_state == "kept" and record["account"]["user_id"] == adult.id
    assert record["item"]["text"] == text and record["item"]["sender"] == adult.zulip_user_id
    monkeypatch.setattr(evidence, "store", lambda *a, **k: 1 / 0)
    assert chatfilter.screen(db, {**message, "message_id": "902"})  # hidden whatever happens to the copy


# ---- the member's own "who looked at my data"
def mine(client, u) -> list[str]:
    return [a["action"] for a in client.get("/v1/staffaudit/me", headers=auth(u)).json()["accesses"]]


def test_a_serious_case_shows_in_the_members_access_list_only_afterwards(client, db, make_user, social, monkeypatch):
    author, reporter, mod = make_user("Author"), make_user("Reporter"), make_user("Mod")
    admin, admin2 = make_user("Admin", is_admin=True), make_user("Admin 2", is_admin=True)
    rep = report(db, reporter, "feed_status", social.post_status(author.mastodon_account_id, SECRET))
    assert client.post(f"/v1/moderation/queue/{rep.id}/keep", json=WHY, headers=auth(mod, "moderator")).status_code == 201
    row, = rows(db)
    monkeypatch.setenv("AGORA_STAFF_TWO_PERSON", "1")
    grant = client.post("/v1/staffaudit/break-glass", headers=auth(admin, "admin"), json={
        "action": "moderation.evidence_read", "subject_user_ids": [author.id], "resource_type": "evidence", "resource_id": row.id,
        **WHY}).json()["id"]
    assert client.post(f"/v1/staffaudit/break-glass/{grant}/approve", headers=auth(admin2, "admin")).status_code == 200
    assert client.post(f"/v1/moderation/evidence/{row.id}/read", json={**WHY, "grant_id": grant},
                       headers=auth(admin, "admin")).status_code == 200
    assert mine(client, author) == []
    staff = [a["action"] for a in client.get("/v1/staffaudit/log", headers=auth(admin, "admin")).json()]
    assert {"moderation.evidence_keep", "moderation.evidence_read"} <= set(staff)  # never held back from oversight
    row.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    shown = {"moderation.evidence_keep", "moderation.evidence_read", "staffaudit.break_glass_approve"}
    assert set(mine(client, author)) == shown
    api.purge_evidence(db)
    db.commit()
    assert set(mine(client, author)) == shown


def test_other_cases_and_other_staff_access_show_at_once(client, db, make_user, social):
    author, reporter, mod = make_user("Author"), make_user("Reporter"), make_user("Mod")
    rep = report(db, reporter, "feed_status", social.post_status(author.mastodon_account_id, SECRET), "sexual")
    client.post(f"/v1/moderation/queue/{rep.id}/keep", json=WHY, headers=auth(mod, "moderator"))
    assert mine(client, author) == ["moderation.evidence_keep"]
    serious = report(db, reporter, "feed_status", social.post_status(author.mastodon_account_id, SECRET))
    client.post(f"/v1/moderation/queue/{serious.id}/keep", json=WHY, headers=auth(mod, "moderator"))
    client.post(f"/v1/moderation/queue/{serious.id}/resolve", json={"action": "warn"}, headers=auth(mod, "moderator"))
    assert sorted(mine(client, author)) == ["moderation.evidence_keep", "moderation.resolve"]
