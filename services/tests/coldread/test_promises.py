"""What Cold Read promises: a deleted abstract is gone, few people see it, and no reader learns whose it is."""
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from agora.core.db import session_factory
from agora.core.ids import utcnow
from agora.modules.coldread import ai, reading, service
from agora.modules.coldread.models import CRAssignment, CRReading, CRSubmission
from agora.modules.coldread.words import key_terms
from tests.conftest import auth

from .test_coldread import ABS, ANS

AI_JSON = '{"about": "summary of the unpublished abstract", "found": "x", "matters": "y", "confused": "z"}'


@pytest.fixture
def cold(db, make_user):
    author, readers = make_user("Author"), [make_user(f"R{i}") for i in range(8)]
    for r in readers:
        service.volunteer(db, r.id)
    db.commit()
    return author, {r.id: r for r in readers}


def _invited(db):
    db.expire_all()
    return list(db.scalars(select(CRAssignment).where(CRAssignment.status == "invited").order_by(CRAssignment.created_at)))


def _meanwhile(work, answer=AI_JSON):
    """A model call during which someone else does `work` in a transaction of their own."""
    def ask(*_a, **_k):
        other = session_factory()()
        work(other)
        other.commit()
        other.close()
        return answer
    return ask


@pytest.mark.parametrize("call", [ai.add_ai_reader, ai.compare])
def test_nothing_is_kept_when_the_abstract_is_deleted_during_a_model_call(db, cold, monkeypatch, call):
    author, _ = cold
    s = service.submit(db, author.id, ABS, "T")
    db.add(CRReading(submission_id=s["id"], ai=True, label="AI reader", understood=ANS))
    db.commit()
    monkeypatch.setattr(ai, "opted_in", lambda *_: True)
    monkeypatch.setattr(ai, "_ask", _meanwhile(lambda o: service.delete_submission(o, s["id"], author.id)))
    with pytest.raises(HTTPException) as e:
        call(db, s["id"], author.id)
    db.rollback()
    assert e.value.status_code == 404
    assert db.get(CRSubmission, s["id"]) is None and not list(db.scalars(select(CRReading)))


def test_two_ai_readers_at_most_even_when_asked_at_once(db, cold, monkeypatch):
    author, _ = cold
    s = service.submit(db, author.id, ABS, "T")
    db.commit()
    add = lambda o: o.add_all([CRReading(submission_id=s["id"], ai=True, understood=ANS) for _ in range(2)])
    monkeypatch.setattr(ai, "opted_in", lambda *_: True)
    monkeypatch.setattr(ai, "_ask", _meanwhile(add))
    with pytest.raises(HTTPException) as e:
        ai.add_ai_reader(db, s["id"], author.id)
    assert e.value.status_code == 400


def test_a_reading_reported_during_a_comparison_does_not_come_back_in_it(db, cold, monkeypatch):
    author, _ = cold
    s = service.submit(db, author.id, ABS, "T")
    a = _invited(db)[0]
    reading.open_read(db, a.id, a.reader_id, True)
    reading.answer(db, a.id, a.reader_id, ANS, now=utcnow() + timedelta(seconds=90))
    db.commit()
    rid = db.scalar(select(CRReading.id))
    monkeypatch.setattr(ai, "opted_in", lambda *_: True)
    monkeypatch.setattr(ai, "_ask", _meanwhile(lambda o: service.report_reading(o, rid, author.id, "hate", ""), "Reader 1 said hateful things"))
    with pytest.raises(HTTPException) as e:
        ai.compare(db, s["id"], author.id)
    db.rollback()
    assert e.value.status_code == 409 and service.author_view(db, s["id"], author.id)["comparison"] is None


def test_blocking_a_suspect_tells_a_reader_nothing(client, db, cold):
    author, readers = cold
    service.submit(db, author.id, ABS, "T")
    db.commit()
    a = _invited(db)[0]
    me = auth(readers[a.reader_id])
    before = client.get("/v1/coldread/invitations", headers=me).json()
    assert len(before) == 1
    for uid in [u for u in readers if u != a.reader_id][:1] + [author.id]:
        assert client.post(f"/v1/moderation/blocks/{uid}", headers=me).status_code < 300
        assert client.get("/v1/coldread/invitations", headers=me).json() == before
    r = client.post(f"/v1/coldread/reads/{a.id}/open", json={"ack_confidentiality": True}, headers=me)
    assert r.status_code == 200 and r.json()["text"]
    db.expire_all()
    reading.answer(db, a.id, a.reader_id, ANS, now=utcnow() + timedelta(seconds=90))
    service.submit(db, author.id, ABS + " Second.", "T2")  # the block holds from the next pairing on
    db.commit()
    assert a.reader_id not in {x.reader_id for x in _invited(db) if x.submission_id != a.submission_id}


def test_few_people_see_an_abstract_and_the_author_sees_how_many(db, cold):
    author, _ = cold
    s = service.submit(db, author.id, ABS, "T")
    db.commit()
    seen = set()
    while asks := _invited(db):  # everyone opens it and leaves
        a = asks[0]
        assert reading.open_read(db, a.id, a.reader_id, True)["text"]
        seen.add(a.reader_id)
        reading.decline(db, a.id, a.reader_id)
        db.commit()
    v = service.author_view(db, s["id"], author.id)
    assert (v["readers_wanted"], v["opened_by"], v["max_opens"], len(seen), v["status"]) == (2, 4, 4, 4, "closed")


def test_declining_without_opening_does_not_use_up_a_place(db, cold):
    author, _ = cold
    s = service.submit(db, author.id, ABS, "T")
    for _ in range(5):
        a = _invited(db)[0]
        reading.decline(db, a.id, a.reader_id)
    v = service.author_view(db, s["id"], author.id)
    assert (v["opened_by"], v["pending_readers"], v["status"]) == (0, 2, "open")


def test_the_seal_never_holds_the_title(client, db, cold):
    from agora.modules.seal.models import Seal
    author, _ = cold
    s = client.post("/v1/coldread/submissions", json={"title": "Secret unpublished title", "abstract": ABS}, headers=auth(author)).json()
    assert s["seal_id"]
    assert client.delete(f"/v1/coldread/submissions/{s['id']}", headers=auth(author)).status_code == 200
    assert "Secret" not in str(db.get(Seal, s["seal_id"]).meta)


def test_closing_after_two_weeks_ends_the_waiting_invitations(client, db, cold):
    author, readers = cold
    s = service.submit(db, author.id, ABS, "T")
    db.get(CRSubmission, s["id"]).created_at = utcnow() - timedelta(days=15)
    db.commit()
    rid = _invited(db)[0].reader_id
    assert service.maintenance(db)["closed"] == 1
    db.commit()
    assert _invited(db) == [] and client.get("/v1/coldread/invitations", headers=auth(readers[rid])).json() == []


def test_only_words_that_carry_the_subject_are_checked():
    terms = key_terms("However, these results show that gene drives significantly reduce malaria mosquitoes between 2019 and 2021, "
                      "which suggests further studies would provide important evidence about resistance alleles.")
    assert terms == ["gene", "drives", "malaria", "mosquitoes", "resistance", "alleles"]
