"""Known-image check on uploads (moderation/imagescan.py). Made-up bytes and a fake service: nothing leaves the test."""
from __future__ import annotations

import logging

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from agora.modules.moderation import api, evidence, imagescan
from agora.modules.moderation.models import AuditLog, Evidence, ModAction, Report
from tests.conftest import auth

KNOWN = b"\x89PNG\r\n\x1a\nmade-up picture for this test"
FINE = b"\xff\xd8\xffanother made-up picture"


@pytest.fixture
def scanner(monkeypatch):
    fake = imagescan.FakeImageScanner(known=(KNOWN,))
    imagescan.set_scanner(fake)
    monkeypatch.setenv("AGORA_IMAGE_SCAN", "arachnid")
    yield fake
    imagescan.set_scanner(None)


def refused(user, data) -> HTTPException:
    with pytest.raises(HTTPException) as e:
        api.check_image(user.id, data, "feed")
    return e.value


def test_off_by_default(db, make_user, monkeypatch):
    monkeypatch.delenv("AGORA_IMAGE_SCAN", raising=False)
    fake = imagescan.FakeImageScanner(known=(KNOWN,))
    imagescan.set_scanner(fake)
    try:
        assert api.check_image(make_user().id, KNOWN, "feed") is None and fake.calls == 0
    finally:
        imagescan.set_scanner(None)


def test_a_match_is_refused_held_and_reported_even_when_the_request_rolls_back(client, db, make_user, scanner, caplog):
    u, mod, admin = make_user("U"), make_user("Mod"), make_user("Admin", is_admin=True)
    caplog.set_level(logging.DEBUG)
    err = refused(u, KNOWN)
    assert err.status_code == 400 and "match" not in err.detail and "report" not in err.detail  # nothing to learn from it
    db.rollback()
    rep = db.scalars(select(Report)).one()
    assert (rep.source, rep.reason, rep.target_user_id, rep.status) == ("system", "minor", u.id, "open")
    row = db.scalars(select(Evidence)).one()
    assert row.trigger == "image_match" and not db.scalars(select(ModAction)).all()  # a person decides about the account
    assert row.digest not in caplog.text and "made-up" not in caplog.text
    # Staff see that a picture is held, never the picture.
    out = client.post(f"/v1/moderation/evidence/{row.id}/read", json={"reason": "incident procedure"}, headers=auth(admin, "admin"))
    assert out.json()["record"]["image"].keys() == {"type", "size", "sha256"} and out.json()["record"]["image"]["type"] == "image/png"
    assert "sealed" not in out.text and row.digest not in client.get("/v1/moderation/queue", headers=auth(mod, "moderator")).text
    assert evidence.held_image(db, row.id, admin.id, "handing over to the police") == KNOWN
    assert db.scalars(select(AuditLog).where(AuditLog.action == "evidence.image_read")).one()
    # The same upload again is refused again without a second report.
    refused(u, KNOWN)
    assert len(db.scalars(select(Report)).all()) == 1


def test_a_clean_picture_leaves_no_trace(db, make_user, scanner):
    assert api.check_image(make_user().id, FINE, "avatar") is None and scanner.calls == 1
    assert not db.scalars(select(Evidence)).all() and not db.scalars(select(AuditLog)).all()


def test_service_down_holds_by_default_or_lets_through_by_choice(db, make_user, scanner, monkeypatch):
    u = make_user()
    scanner.down = True
    err = refused(u, FINE)
    assert err.status_code == 503 and err.headers["Retry-After"] and not db.scalars(select(Evidence)).all()
    monkeypatch.setenv("AGORA_IMAGE_SCAN_ON_ERROR", "alow")  # a typing error is not permission
    assert refused(u, FINE).status_code == 503
    monkeypatch.setenv("AGORA_IMAGE_SCAN_ON_ERROR", "allow")
    assert api.check_image(u.id, FINE, "feed") is None
    assert db.scalars(select(AuditLog)).one().action == "image.unchecked"
    scanner.down = False
    assert refused(u, KNOWN).status_code == 400  # the choice never covers a match


def test_a_wrong_setup_does_not_let_pictures_through(make_user, monkeypatch):
    u = make_user()
    monkeypatch.setenv("AGORA_IMAGE_SCAN", "arachnd")
    assert refused(u, FINE).status_code == 503
    monkeypatch.setenv("AGORA_IMAGE_SCAN", "arachnid")  # no sign-in configured
    monkeypatch.delenv("AGORA_ARACHNID_USERNAME", raising=False)
    assert refused(u, FINE).status_code == 503


def test_a_failure_to_record_still_refuses(make_user, scanner, monkeypatch):
    u = make_user()
    monkeypatch.setattr(imagescan, "_hold", lambda *a: 1 / 0)
    assert refused(u, KNOWN).status_code == 400


@pytest.mark.parametrize(("answer", "match"), [
    ({"classification": "no-known-match", "match_type": None}, False),
    ({"classification": "csam", "match_type": "near"}, True),
    ({"classification": "harmful-abusive-material", "match_type": "exact"}, True),
    ({"classification": "a-new-category"}, True)])
def test_the_real_client_reads_the_service_answer(answer, match):
    seen = []

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json=answer)

    out = imagescan.ArachnidShield("user", "pass", httpx.MockTransport(handle)).scan(FINE, "image/jpeg")
    assert out.match is match and seen[0].content == FINE and seen[0].headers["content-type"] == "image/jpeg"
    assert str(seen[0].url) == imagescan.ARACHNID_URL and seen[0].headers["authorization"].startswith("Basic ")


@pytest.mark.parametrize("response", [
    httpx.Response(401, json={"detail": "no"}), httpx.Response(500), httpx.Response(200, text="<html>"),
    httpx.Response(200, json={}), httpx.Response(200, json=[]), httpx.Response(302, headers={"location": "https://elsewhere.example"})])
def test_an_unclear_answer_is_a_failure_never_a_pass(response):
    with pytest.raises(imagescan.ScanFailed):
        imagescan.ArachnidShield("user", "pass", httpx.MockTransport(lambda _r: response)).scan(FINE, "image/jpeg")


def test_no_trying_out_other_copies_while_a_match_waits_for_staff(client, db, make_user, scanner):
    u, other, mod = make_user("U"), make_user("Other"), make_user("Mod")
    refused(u, KNOWN)
    calls = scanner.calls
    assert refused(u, FINE).status_code == 400 and scanner.calls == calls  # not even asked
    assert api.check_image(other.id, FINE, "feed") is None  # nobody else is affected
    rep = db.scalars(select(Report)).one()
    client.post(f"/v1/moderation/queue/{rep.id}/resolve", json={"action": "dismiss"}, headers=auth(mod, "moderator"))
    assert api.check_image(u.id, FINE, "feed") is None
    assert refused(u, KNOWN).status_code == 400  # a dismissed report never makes the picture itself acceptable


def test_an_hourly_limit_that_a_refused_request_cannot_undo(db, make_user, scanner, monkeypatch):
    monkeypatch.setattr(imagescan, "PER_HOUR", 2)
    u = make_user()
    for _ in range(2):
        api.check_image(u.id, FINE, "feed")
        db.rollback()
    assert refused(u, FINE).status_code == 429 and scanner.calls == 2
