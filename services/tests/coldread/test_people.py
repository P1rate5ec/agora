"""Who is asked, what a reader and an author may learn and do, the server's clock, reports, blocks, upkeep, AI consent."""
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from agora.core import events
from agora.core.ids import utcnow
from agora.modules.coldread import ai, reading, service
from agora.modules.coldread import api as cr_api
from agora.modules.coldread.models import CRAssignment, CRReading, CRSubmission, CRVolunteer
from agora.modules.moderation import service as moderation
from agora.modules.notifications.models import NotificationItem
from tests.conftest import auth

from .test_coldread import ABS, ANS

LATER = timedelta(seconds=90)


@pytest.fixture
def author(make_user):
    return make_user("Author")


@pytest.fixture
def readers(db, make_user):
    out = [make_user(f"R{i}") for i in range(4)]
    for u in out:
        service.volunteer(db, u.id)
    db.commit()
    return {u.id: u for u in out}


def _asks(db, status="invited"):
    db.expire_all()
    return list(db.scalars(select(CRAssignment).where(CRAssignment.status == status).order_by(CRAssignment.created_at)))


def _read(db, a, **kw):
    reading.open_read(db, a.id, a.reader_id, True)
    reading.answer(db, a.id, a.reader_id, ANS, now=utcnow() + LATER, **kw)
    db.commit()


# ---- who is asked
def test_blocked_unreachable_and_coauthor_volunteers_are_never_asked(db, author, readers, monkeypatch):
    from agora.modules.integrations import api as integ
    a, b, c, d = readers.values()
    moderation.block(db, a.id, author.id)
    b.status = "deactivated"
    monkeypatch.setattr(integ, "coauthor_keys", lambda db, uid: {"k-c"} if uid == author.id else set())
    monkeypatch.setattr(integ, "own_author_keys", lambda db, uid: {"k-c"} if uid == c.id else {uid})
    db.commit()
    assert service.submit(db, author.id, ABS)["invited"] == 1
    assert [x.reader_id for x in _asks(db)] == [d.id]


def test_a_broken_safety_check_stops_the_matching(db, author, readers, monkeypatch):
    from agora.modules.requests import api as requests

    def boom(*a):
        raise RuntimeError("down")
    monkeypatch.setattr(requests, "connections_of", boom)
    with pytest.raises(RuntimeError):
        service.submit(db, author.id, ABS)


def test_field_targets(db, author, readers, monkeypatch):
    from agora.modules.matching import api as matching
    ids = list(readers)
    fields = {author.id: {"Physics"}, ids[0]: {"Physics"}, ids[1]: {"History"}}
    monkeypatch.setattr(matching, "fields_of", lambda db, uid: fields.get(uid, set()))
    service.submit(db, author.id, ABS, target="outside_field")  # an unknown field is not "outside"
    assert [a.reader_id for a in _asks(db)] == [ids[1]]
    service.submit(db, author.id, ABS, target="field", target_field="physics")
    assert {a.reader_id for a in _asks(db)} == {ids[0], ids[1]}
    fields.pop(author.id)
    with pytest.raises(HTTPException) as e:
        service.submit(db, author.id, ABS, target="outside_field")
    assert "profile" in e.value.detail


def test_deleting_does_not_earn_more_submissions_and_text_is_checked(client, db, author, readers):
    for _ in range(3):
        sid = client.post("/v1/coldread/submissions", json={"abstract": ABS}, headers=auth(author)).json()["id"]
        assert client.delete(f"/v1/coldread/submissions/{sid}", headers=auth(author)).status_code == 200
    assert client.post("/v1/coldread/submissions", json={"abstract": ABS}, headers=auth(author)).status_code == 429


def test_the_content_filter_covers_the_abstract(db, author, monkeypatch):
    from agora.modules.moderation import api as mod
    monkeypatch.setattr(mod, "check_text", lambda t: ("folding" not in t, ["x"]))
    with pytest.raises(HTTPException) as e:
        service.submit(db, author.id, ABS)
    assert e.value.status_code == 400


# ---- the 60 seconds
def test_a_reload_keeps_the_read_and_never_adds_time(db, author, readers):
    service.submit(db, author.id, ABS, "T")
    a = _asks(db)[0]
    now = utcnow()
    with pytest.raises(HTTPException) as e:  # not opened: no text by this door
        reading.current_read(db, a.id, a.reader_id, now)
    assert e.value.status_code == 404
    assert reading.open_read(db, a.id, a.reader_id, True, now)["seconds_left"] == 60
    r = reading.current_read(db, a.id, a.reader_id, now + timedelta(seconds=40))
    assert (r["seconds_left"], r["text"], r["title"]) == (20, ABS, "T")
    for s in (60, 61, 600):
        r = reading.current_read(db, a.id, a.reader_id, now + timedelta(seconds=s))
        assert (r["seconds_left"], r["text"], r["title"]) == (0, "", "") and r["questions"]
    with pytest.raises(HTTPException):
        reading.current_read(db, a.id, a.reader_id, now + timedelta(minutes=31))
    other = next(i for i in readers if i != a.reader_id)
    with pytest.raises(HTTPException) as e:
        reading.current_read(db, a.id, other, now)
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e:
        reading.answer(db, a.id, a.reader_id, ANS, now=now + timedelta(minutes=31))
    assert e.value.status_code == 409


def test_the_authors_block_is_checked_again_when_the_read_opens(db, author, readers):
    service.submit(db, author.id, ABS)
    a = _asks(db)[0]
    moderation.block(db, author.id, a.reader_id)
    db.commit()
    assert reading.invitations(db, a.reader_id) == []
    with pytest.raises(HTTPException) as e:
        reading.open_read(db, a.id, a.reader_id, True)
    assert e.value.status_code == 404


def test_declining_asks_someone_else_and_never_again_holds(client, db, author, readers):
    service.submit(db, author.id, ABS)
    db.commit()
    a = _asks(db)[0]
    h = auth(readers[a.reader_id])
    assert client.post(f"/v1/coldread/reads/{a.id}/decline", json={"never_again": True}, headers=h).status_code == 200
    assert client.post(f"/v1/coldread/reads/{a.id}/decline", json={}, headers=h).status_code == 409
    now_asked = {x.reader_id for x in _asks(db)}
    assert len(now_asked) == 2 and a.reader_id not in now_asked
    sid = db.scalar(select(CRSubmission.id))
    service.delete_submission(db, sid, author.id)
    for _ in range(2):
        service.submit(db, author.id, ABS)
    assert a.reader_id not in {x.reader_id for x in _asks(db)}


def test_pausing_hands_back_invitations(client, db, author, readers):
    service.submit(db, author.id, ABS)
    db.commit()
    a = _asks(db)[0]
    h = auth(readers[a.reader_id])
    assert client.get("/v1/coldread/me", headers=h).json()["volunteer"] is True
    client.post("/v1/coldread/volunteer", json={"active": False}, headers=h)
    assert client.get("/v1/coldread/me", headers=h).json()["volunteer"] is False
    assert client.get("/v1/coldread/invitations", headers=h).json() == []
    assert service.maintenance(db)["invited"] == 1  # the place goes to someone else


# ---- anonymity, thanks, reports
def test_thanks_by_name_only_with_the_readers_yes(db, author, readers):
    service.submit(db, author.id, ABS)
    shy, open_ = _asks(db)
    _read(db, shy)
    _read(db, open_, thanks_ok=True)
    v = service.author_view(db, shy.submission_id, author.id)
    assert v["status"] == "closed"  # both places are read
    assert not any(r in str(v) for r in readers)
    by = {r["can_thank_by_name"]: r["id"] for r in v["readings"]}
    assert service.mark_helpful(db, by[False], author.id, True) == {"helpful": True, "assist_created": False}
    assert service.mark_helpful(db, by[True], author.id, True, "short")["assist_created"] is True
    told = db.scalars(select(NotificationItem).where(NotificationItem.kind == "coldread.helpful")).all()
    assert [n.user_id for n in told] == [shy.reader_id] and author.id not in str([(n.title, n.body, n.data) for n in told])
    me = service.me(db, shy.reader_id)
    assert (me["reads_given"], me["helpful_reads"], me["readers_next"]) == (1, 1, 3)


def test_a_reported_reading_disappears_earns_nothing_and_reaches_moderators(client, db, author, readers):
    from agora.modules.moderation.models import Report
    service.submit(db, author.id, ABS)
    a = _asks(db)[0]
    _read(db, a)
    rid = db.scalar(select(CRReading.id))
    r = client.post(f"/v1/coldread/readings/{rid}/report", json={"reason": "harassment", "details": "rude"}, headers=auth(author))
    assert r.status_code == 201 and a.reader_id not in r.text
    db.expire_all()
    rep = db.scalar(select(Report))
    assert rep.target_user_id == a.reader_id and ANS["about"] in rep.details
    assert service.author_view(db, a.submission_id, author.id)["readings"] == []
    assert service.my_submissions(db, author.id, 10, 0)["items"][0]["readings"] == 0
    assert service.reads_given(db, a.reader_id) == 0
    assert client.post(f"/v1/coldread/readings/{rid}/helpful", json={"helpful": True}, headers=auth(author)).status_code == 404


def test_a_reader_reports_only_what_they_opened(client, db, author, readers):
    from agora.modules.moderation.models import Report
    service.submit(db, author.id, ABS)
    db.commit()
    a = _asks(db)[0]
    url, h = f"/v1/coldread/reads/{a.id}/report", auth(readers[a.reader_id])
    assert client.post(url, json={"reason": "hate"}, headers=h).status_code == 404
    client.post(f"/v1/coldread/reads/{a.id}/open", json={"ack_confidentiality": True}, headers=h)
    r = client.post(url, json={"reason": "hate"}, headers=h)
    assert r.status_code == 201 and author.id not in r.text
    assert db.scalar(select(Report)).target_user_id == author.id


# ---- authors
def test_my_submissions_lists_only_mine(client, db, author, readers):
    service.submit(db, author.id, ABS, "First")
    _read(db, _asks(db)[0])
    r = client.get("/v1/coldread/submissions", headers=auth(author)).json()
    assert [(i["title"], i["readings"], i["readers_wanted"]) for i in r["items"]] == [("First", 1, 2)] and r["more"] is False
    assert client.get("/v1/coldread/submissions", headers=auth(next(iter(readers.values())))).json()["items"] == []


def test_the_comparison_shows_what_nobody_picked_up(db, author, readers):
    sid = service.submit(db, author.id, ABS)["id"]
    _read(db, _asks(db)[0])
    v = service.author_view(db, sid, author.id)
    assert v["abstract"] == ABS and "protein" in v["readings"][0]["terms_used"]
    assert "fluorescence" in v["terms_missed_by_all"] and "protein" not in v["terms_missed_by_all"]


def test_closing_and_deleting_keep_the_readers_credit(client, db, author, readers):
    sid = service.submit(db, author.id, ABS)["id"]
    a = _asks(db)[0]
    _read(db, a)
    assert client.post(f"/v1/coldread/submissions/{sid}/close", headers=auth(author)).json()["pending_readers"] == 0
    client.delete(f"/v1/coldread/submissions/{sid}", headers=auth(author))
    db.expire_all()
    assert db.scalar(select(CRReading)) is None and service.reads_given(db, a.reader_id) == 1


# ---- upkeep
def test_maintenance_expires_replaces_and_stops(db, author, readers):
    service.submit(db, author.id, ABS)
    first = {a.reader_id for a in _asks(db)}
    now = utcnow()
    out = service.maintenance(db, now + timedelta(days=4))
    assert (out["expired"], out["invited"]) == (2, 2)
    assert first.isdisjoint({a.reader_id for a in _asks(db)})
    assert service.maintenance(db, now + timedelta(days=15))["closed"] == 1
    assert service.maintenance(db, now + timedelta(days=15))["invited"] == 0
    from agora.jobs import REGISTRY
    assert "coldread.maintenance" in REGISTRY


# ---- AI: opt-in on both sides, labelled, confidential
def test_a_readers_words_go_to_ai_only_with_their_yes(db, author, readers, fake_llm, monkeypatch):
    from agora.modules.agents import api as agents_api
    sid = service.submit(db, author.id, ABS)["id"]
    yes, no = _asks(db)
    reading.open_read(db, yes.id, yes.reader_id, True)
    reading.answer(db, yes.id, yes.reader_id, {**ANS, "about": "the consenting reader"}, now=utcnow() + LATER)
    reading.open_read(db, no.id, no.reader_id, True)
    reading.answer(db, no.id, no.reader_id, {**ANS, "about": "the refusing reader"}, now=utcnow() + LATER)
    allowed = {yes.reader_id}
    monkeypatch.setattr(agents_api, "ai_opted_in", lambda db, uid: uid in allowed)
    assert ai.compare(db, sid, author.id)["by"] == "heuristic" and fake_llm.calls == []  # the author said no
    allowed.add(author.id)
    fake_llm.responses = ["What came across: folding."]
    out = ai.compare(db, sid, author.id)
    sent = str(fake_llm.calls)
    assert out["by"] == "llm" and "1 of 2 readings were left out" in out["comparison"]
    assert "consenting reader" in sent and "refusing reader" not in sent and ABS not in fake_llm.calls[0]["system"]


def test_the_ai_reader_is_opt_in_labelled_limited_and_honest_when_down(client, db, author, fake_llm, monkeypatch):
    from agora.modules.agents import api as agents_api
    sid = service.submit(db, author.id, ABS)["id"]
    db.commit()
    url = f"/v1/coldread/submissions/{sid}/ai-reader"
    assert client.post(url, headers=auth(author)).status_code == 400
    monkeypatch.setattr(agents_api, "ai_opted_in", lambda db, uid: True)
    assert client.post(url, headers=auth(author)).status_code == 503  # the fake model's echo is not a reading
    assert db.scalar(select(CRReading)) is None
    good = '```json\n{"about": "folding", "found": "slower", "matters": "cells", "confused": "jargon"}\n```'
    fake_llm.responses = [good, good]
    assert client.post(url, headers=auth(author)).json()["label"] == "AI reader (not a person)"
    assert client.post(url, headers=auth(author)).status_code == 200
    assert client.post(url, headers=auth(author)).status_code == 400
    monkeypatch.setattr("agora.core.release.is_running", lambda m: m != "agents")
    assert client.post(url, headers=auth(author)).status_code == 503
    assert client.get("/v1/coldread/me", headers=auth(author)).json()["ai_ready"] is False


def test_unpublished_text_needs_a_confirmed_provider(db, author, monkeypatch):
    from agora.modules.agents import api as agents_api
    sid = service.submit(db, author.id, ABS)["id"]
    seen = []
    monkeypatch.setattr(agents_api, "ai_opted_in", lambda db, uid: True)
    monkeypatch.setattr(agents_api, "ask_llm", lambda *a, confidential=False, **k: seen.append(confidential) or '{"about": "x"}')
    ai.add_ai_reader(db, sid, author.id)
    ai.compare(db, sid, author.id)
    assert seen == [True, True]


# ---- data rights, staff
def test_export_and_deletion(client, db, author, readers, make_user):
    service.submit(db, author.id, ABS)
    a = _asks(db)[0]
    _read(db, a)
    exp = cr_api.export_user_data(db, a.reader_id)
    assert exp["volunteer"] and exp["reads"][0]["my_answers"]["about"] == ANS["about"] and author.id not in str(exp)
    mine = cr_api.export_user_data(db, author.id)
    assert mine["submissions"][0]["abstract"] == ABS and a.reader_id not in str(mine)
    events.publish(db, "user.deleted", {"user_id": a.reader_id})
    db.expire_all()
    assert db.get(CRAssignment, a.id).reader_id is None and db.scalar(select(CRReading)) is not None
    assert db.scalar(select(CRVolunteer).where(CRVolunteer.user_id == a.reader_id)) is None
    events.publish(db, "user.deleted", {"user_id": author.id})
    db.expire_all()
    assert db.scalar(select(CRSubmission)) is None and db.scalar(select(CRReading)) is None
    assert all(x.author_id is None for x in db.scalars(select(CRAssignment)))
    out = client.get("/v1/coldread/staff/outcomes", headers=auth(make_user("M"), "moderator")).json()
    assert out["read"] == 1 and all(isinstance(v, int) for v in out.values())


def test_agents_and_unchecked_accounts_stay_out(client, make_user):
    bot = make_user("Bot", is_agent=True, owner_user_id=make_user("O").id)
    for path, body in (("volunteer", {}), ("submissions", {"abstract": ABS}), ("reads/x/open", {"ack_confidentiality": True}), ("reads/x/answer", ANS)):
        assert client.post(f"/v1/coldread/{path}", json=body, headers=auth(bot)).status_code == 403
