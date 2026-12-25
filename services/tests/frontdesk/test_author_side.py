"""Running a desk: proof of authorship, people-only mode, approval of the first AI answers, corrections, helpers,
blocks and bans, limits, jobs, moderators and data rights."""
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from agora.core import events
from agora.core.ids import utcnow
from agora.modules.frontdesk import api as fd_api
from agora.modules.frontdesk import queue
from agora.modules.frontdesk import service as svc
from agora.modules.frontdesk.models import Desk, DeskNote, DeskQuestion
from agora.modules.moderation import service as moderation
from tests.conftest import auth

from .conftest import DOI, PAPER, PRIVATE_BODY, add_note, notices

GAS = ("Where to buy gas", "Order argon cylinders from any welding supplier.")
ASK_GAS = "Where do I buy argon gas cylinders?"


def _ask(client, desk, user=None, text=ASK_GAS):
    return client.post(f"/v1/frontdesk/public/{desk['slug']}/ask", json={"text": text}, headers=auth(user) if user else {})


def _d(desk, rest=""):
    return f"/v1/frontdesk/desks/{desk['id']}{rest}"


# ---- authorship
def test_an_unverified_import_is_a_claim_not_a_proof(client, db, make_user, monkeypatch, fake_integrations):
    u = make_user("Claimer")
    for work in ({"doi": DOI, "unverified": True}, {"doi": DOI}):  # an unmarked record is treated as a claim too
        monkeypatch.setattr(fake_integrations, "works_for", lambda db, uid, w=work: [w])
        assert svc.verify_authorship(db, u.id, PAPER) == ""
    monkeypatch.setattr(fake_integrations, "works_for", lambda db, uid: [{"doi": DOI, "unverified": True}])
    d = client.post("/v1/frontdesk/desks", json={"identifier": DOI}, headers=auth(u)).json()
    assert d["status"] == "pending_verification" and not d["verified_author"]


def test_a_proven_author_replaces_an_unproven_claim_without_getting_its_notes(client, make_user, author, db):
    squatter = make_user("Squatter")
    first = client.post("/v1/frontdesk/desks", json={"identifier": DOI}, headers=auth(squatter)).json()
    assert first["status"] == "pending_verification"
    add_note(client, squatter, first, "Mine", "My own private words")
    assert client.post("/v1/frontdesk/desks", json={"identifier": DOI}, headers=auth(make_user("Third"))).status_code == 409
    d = client.post("/v1/frontdesk/desks", json={"identifier": DOI}, headers=auth(author)).json()
    assert d["status"] == "active" and d["slug"] == first["slug"] and d["id"] != first["id"]
    assert client.get(_d(d, "/notes"), headers=auth(author)).json() == []
    assert client.get(_d(first), headers=auth(squatter)).json()["status"] == "superseded"
    assert client.get(_d(first, "/notes"), headers=auth(squatter)).json()  # still theirs
    mod = make_user("Mod")
    assert client.post(_d(first, "/verify"), headers=auth(mod, "moderator")).status_code == 409


def test_the_owner_can_check_again_after_proving_it(client, make_user, fake_integrations):
    u = make_user("Late")
    d = client.post("/v1/frontdesk/desks", json={"identifier": DOI}, headers=auth(u)).json()
    still = client.post("/v1/frontdesk/desks", json={"identifier": DOI}, headers=auth(u))
    assert (still.status_code, still.json()["id"], still.json()["status"]) == (201, d["id"], "pending_verification")
    assert client.post("/v1/frontdesk/desks", json={"identifier": DOI}, headers=auth(make_user("Other"))).status_code == 409
    fake_integrations._mine = u.id
    again = client.post("/v1/frontdesk/desks", json={"identifier": DOI}, headers=auth(u)).json()
    assert again["id"] == d["id"] and again["status"] == "active"


def test_two_papers_with_one_short_address_both_get_a_page(client, author, desk, monkeypatch, fake_integrations):
    other = dict(PAPER, doi="10.1234/abc-2020")
    monkeypatch.setattr(fake_integrations, "resolve_paper", lambda i: other)
    d = client.post("/v1/frontdesk/desks", json={"identifier": "10.1234/abc-2020"}, headers=auth(author))
    assert d.status_code == 201 and d.json()["slug"].startswith(desk["slug"] + "-")


def test_lookups_are_limited_even_when_they_fail(client, make_user):
    u = make_user("Prober")
    codes = [client.post("/v1/frontdesk/desks", json={"identifier": f"10.9/{i}"}, headers=auth(u)).status_code for i in range(21)]
    assert codes == [400] * 20 + [429]


# ---- people-only mode
def test_a_new_desk_never_uses_ai_until_the_author_says_so(client, author, fake_llm, make_user, db):
    d = client.post("/v1/frontdesk/desks", json={"identifier": DOI}, headers=auth(author)).json()
    assert d["ai_answers"] is False and d["ai_answers_wanted"] is False
    add_note(client, author, d, *GAS, quotable=True)
    asker = make_user("A")
    q = _ask(client, d, asker).json()
    assert q["status"] == "escalated" and q["message"] == "Your question is with the author. Their answer will show here."
    assert fake_llm.calls == []
    assert [n["user_id"] for n in notices(db) if n["kind"] == "frontdesk.question"] == [author.id]
    a = client.post(_d(d, f"/questions/{q['question_id']}/answer"), headers=auth(author), json={"text": "Any supplier.", "publish": True})
    assert a.status_code == 200
    got = client.get("/v1/frontdesk/asked", headers=auth(asker)).json()["items"][0]
    assert got["answer"] == "Any supplier." and got["label"] == svc.AUTHOR_LABEL and got["slug"] == d["slug"]
    # the next reader sees the published answer at once, while their own question still goes to the author
    r = _ask(client, d, make_user("B")).json()
    assert r["status"] == "escalated" and r["similar"][0]["answer"] == "Any supplier."
    assert client.get(f"/v1/frontdesk/public/{d['slug']}").json()["top_questions"][0]["asked"] == 2


@pytest.mark.parametrize("off", ["module", "no_model"])
def test_no_model_means_the_author_answers(client, author, desk, fake_llm, make_user, monkeypatch, off):
    add_note(client, author, desk, *GAS, quotable=True)
    if off == "module":
        monkeypatch.setattr("agora.core.release.is_running", lambda m: m != "agents")
    else:  # production without a model key: the in-memory fake must never answer a reader
        from agora.core import config
        real = config.get_settings()
        fake = real.model_copy(update={"env": "production", "anthropic_api_key": ""})
        monkeypatch.setattr(config, "get_settings", lambda: fake)
        assert svc.ai_ready() is False
        monkeypatch.setattr(svc, "ai_ready", lambda: False)
        monkeypatch.setattr(config, "get_settings", lambda: real)
    assert client.get(f"/v1/frontdesk/public/{desk['slug']}").json()["ai_answers"] is False
    q = _ask(client, desk, make_user("A"))
    assert q.status_code == 200 and q.json()["status"] == "escalated" and fake_llm.calls == []
    r = client.post(_d(desk, f"/questions/{q.json()['question_id']}/draft"), headers=auth(author))
    assert r.status_code == 503 and "not available" in r.text


def test_a_broken_model_never_loses_a_question(client, author, desk, make_user, monkeypatch, db):
    from agora.modules.agents import api as agents_api
    add_note(client, author, desk, *GAS, quotable=True)
    for exc in (RuntimeError("provider down"), HTTPException(status_code=503, detail="paused"), TimeoutError()):
        def boom(*a, e=exc, **k):
            raise e
        monkeypatch.setattr(agents_api, "ask_llm", boom)
        r = _ask(client, desk, make_user("A"))
        assert r.status_code == 200 and r.json()["status"] == "escalated"
    assert len([n for n in notices(db) if n["kind"] == "frontdesk.question"]) == 3


# ---- the author checks the first AI answers
def test_the_author_approves_the_first_answers(client, author, desk, fake_llm, make_user):
    client.patch(_d(desk), headers=auth(author), json={"approve_first": 2})
    add_note(client, author, desk, *GAS, quotable=True)
    fake_llm.responder = lambda s, m: "CONFIDENCE: high\nAny welding supplier [N1]."
    askers = [make_user(f"A{i}") for i in range(4)]
    for u in askers[:2]:
        q = _ask(client, desk, u).json()
        assert q["status"] == "escalated" and "welding" not in str(q)
        row = client.get(_d(desk, "/questions?status=escalated"), headers=auth(author)).json()[0]
        assert row["escalation_reason"] == "needs_approval" and "welding" in row["draft_answer"]
        ok = client.post(_d(desk, f"/questions/{row['id']}/approve"), headers=auth(author), json={})
        assert ok.status_code == 200 and ok.json()["answered_by"] == "approved"
        assert client.post(_d(desk, f"/questions/{row['id']}/approve"), headers=auth(author), json={}).status_code == 409  # double tap
        got = client.get(f"/v1/frontdesk/public/{desk['slug']}/questions/{row['id']}", headers=auth(u)).json()
        assert got["label"] == svc.APPROVED_LABEL and "supplier" in got["citations"][0]["excerpt"]
    assert client.get(_d(desk), headers=auth(author)).json()["approved_count"] == 2
    assert _ask(client, desk, askers[2]).json()["answered_by"] == "desk"  # trusted now
    client.patch(_d(desk), headers=auth(author), json={"approve_first": 5})  # and back to checking
    assert _ask(client, desk, askers[3]).json()["status"] == "escalated"


def test_the_author_can_correct_an_ai_answer(client, author, desk, fake_llm, make_user, db):
    add_note(client, author, desk, *GAS, quotable=True)
    fake_llm.responses = ["CONFIDENCE: high\nWrong [N1]."]
    asker = make_user("A")
    q = _ask(client, desk, asker).json()
    url = _d(desk, f"/questions/{q['question_id']}/answer")
    assert client.post(url, headers=auth(author), json={"text": "Right."}).status_code == 409  # never by accident
    assert client.post(url, headers=auth(author), json={"text": "Right.", "replace": True}).status_code == 200
    got = client.get(f"/v1/frontdesk/public/{desk['slug']}/questions/{q['question_id']}", headers=auth(asker)).json()
    assert (got["answer"], got["label"], got["citations"]) == ("Right.", svc.AUTHOR_LABEL, [])
    assert any(n["kind"] == "frontdesk.answer" and n["user_id"] == asker.id for n in notices(db))


def test_an_answer_given_while_the_model_was_writing_wins(client, author, desk, fake_llm, make_user, db):
    from agora.core.db import session_factory
    add_note(client, author, desk, *GAS, quotable=True)

    def slow(system, messages):
        s = session_factory()()
        q = s.scalar(select(DeskQuestion))
        queue.author_answer(s, s.get(Desk, desk["id"]), q.id, author.id, "From me.")
        s.commit()
        return "CONFIDENCE: high\nFrom the AI [N1]."
    fake_llm.responder = slow
    assert _ask(client, desk, make_user("A")).json()["answer"] == "From me."


def test_preview_shows_what_a_reader_gets_and_stores_nothing(client, author, desk, fake_llm, db):
    add_note(client, author, desk, *GAS, quotable=True)
    add_note(client, author, desk, "Plasma settings", PRIVATE_BODY)
    fake_llm.responses = ["CONFIDENCE: high\nAny supplier [N1]."]
    r = client.post(_d(desk, "/preview"), json={"text": ASK_GAS}, headers=auth(author)).json()
    assert r["answered"] and r["sources"] == [GAS[0]] and "13.56" not in str(fake_llm.calls)
    assert db.scalar(select(DeskQuestion)) is None
    assert client.post(_d(desk, "/ask"), json={"text": ASK_GAS}, headers=auth(author)).status_code == 400


# ---- people: blocks, bans, helpers, ignored askers
def test_blocks_apply_to_asking_answering_and_reading(client, author, desk, make_user, db):
    asker = make_user("A")
    q = _ask(client, desk, asker, "Which rotor?").json()
    moderation.block(db, author.id, asker.id)
    db.commit()
    r = _ask(client, desk, asker, "Which rotor again?")
    assert r.status_code == 403 and "block" not in r.text.lower()
    client.post(_d(desk, f"/questions/{q['question_id']}/answer"), headers=auth(author), json={"text": "JA-20"})
    assert not [n for n in notices(db) if n["user_id"] == asker.id]
    assert client.get(f"/v1/frontdesk/public/{desk['slug']}/questions/{q['question_id']}", headers=auth(asker)).status_code == 404
    assert client.get("/v1/frontdesk/asked", headers=auth(asker)).json()["items"] == []


@pytest.mark.parametrize("status", ["banned", "deactivated"])
def test_a_desk_closes_to_readers_while_its_owner_is_gone(client, author, desk, make_user, db, status):
    author.status = status
    db.commit()
    assert client.get(f"/v1/frontdesk/public/{desk['slug']}").status_code == 404
    assert _ask(client, desk, make_user("A")).status_code == 404 and _ask(client, desk).status_code == 404
    assert client.post(_d(desk, "/ask"), json={"text": "x?"}, headers=auth(make_user("B"))).status_code == 404
    assert fd_api.desk_for_paper(db, DOI) is None
    author.status = "active"
    db.commit()
    assert client.get(f"/v1/frontdesk/public/{desk['slug']}").status_code == 200


def test_ignoring_an_asker_without_learning_who(client, author, desk, make_user):
    pest, other = make_user("Pest"), make_user("Other")
    a, b = (_ask(client, desk, pest, f"Which rotor {i}?").json()["question_id"] for i in range(2))
    r = client.post(_d(desk, f"/questions/{a}/ignore-asker"), headers=auth(author), json={})
    assert r.json()["asker_ignored"] and pest.id not in r.text and "Pest" not in r.text
    assert client.get(_d(desk, "/questions?status=escalated"), headers=auth(author)).json() == []  # b went too
    assert _ask(client, desk, pest).status_code == 403 and _ask(client, desk, other).status_code == 200
    gone = client.get(f"/v1/frontdesk/public/{desk['slug']}/questions/{b}", headers=auth(pest)).json()
    assert gone["message"] == "The author is not answering this question."  # never a blank
    client.post(_d(desk, f"/questions/{a}/ignore-asker"), headers=auth(author), json={"ignore": False})
    assert _ask(client, desk, pest).status_code == 200


def test_visitors_can_be_switched_off(client, author, desk, make_user):
    client.patch(_d(desk), headers=auth(author), json={"allow_anonymous": False})
    assert client.get(f"/v1/frontdesk/public/{desk['slug']}").json()["allow_anonymous"] is False
    assert _ask(client, desk).status_code == 403 and _ask(client, desk, make_user("A")).status_code == 200


def test_helpers_are_invited_reachable_people_and_may_leave(client, author, desk, make_user, db):
    ok, blocked, bot = make_user("Co"), make_user("Foe"), make_user("Bot", is_agent=True)
    moderation.block(db, blocked.id, author.id)
    db.commit()
    texts = {client.post(_d(desk, "/staff"), json={"user_id": i}, headers=auth(author)).text for i in (blocked.id, bot.id, "nobody")}
    assert len(texts) == 1 and "cannot be invited" in texts.pop()
    assert client.post(_d(desk, "/staff"), json={"user_id": ok.id}, headers=auth(author)).json()["staff"][0]["accepted"] is False
    _ask(client, desk, make_user("A"), "Which rotor?")
    assert [n["kind"] for n in notices(db) if n["user_id"] == ok.id] == ["frontdesk.helper"]  # no questions yet
    client.post(_d(desk, "/staff/accept"), headers=auth(ok))
    assert client.get(_d(desk, "/questions"), headers=auth(ok)).status_code == 200
    assert client.delete(_d(desk, f"/staff/{author.id}"), headers=auth(ok)).status_code == 403
    assert client.delete(_d(desk), headers=auth(ok)).status_code == 403
    assert client.delete(_d(desk, f"/staff/{ok.id}"), headers=auth(ok)).json() == {"left": True}
    assert client.get(_d(desk), headers=auth(ok)).status_code == 404
    assert client.post(_d(desk, "/staff/accept"), headers=auth(ok)).status_code == 404


def test_agents_cannot_run_a_desk(client, author, desk, make_user):
    bot = make_user("Bot", is_agent=True, owner_user_id=author.id)
    assert client.post("/v1/frontdesk/desks", json={"identifier": DOI}, headers=auth(bot)).status_code == 403
    assert _ask(client, desk, bot).status_code == 403


# ---- alerts and jobs
def test_a_rush_becomes_one_digest_and_alerts_hold_no_question_text(client, author, desk, make_user, db, monkeypatch):
    monkeypatch.setattr(queue, "INSTANT_PER_HOUR", 2)
    for i in range(5):
        _ask(client, desk, make_user(f"A{i}"), f"Which zebrafish rotor {i}?")
    mine = [n for n in notices(db) if n["kind"] == "frontdesk.question"]
    assert len(mine) == 2
    assert queue.send_due_digests(db) == 0  # too fresh: a request may still be at work on them
    assert queue.send_due_digests(db, utcnow() + timedelta(minutes=11)) == 3
    assert queue.send_due_digests(db, utcnow() + timedelta(minutes=12)) == 0  # idempotent
    from agora.modules.notifications.models import NotificationItem
    assert "zebrafish" not in " ".join(f"{n.title} {n.body} {n.data}" for n in db.scalars(select(NotificationItem)))


def test_daily_digest_once_a_day_and_never_while_away(client, author, desk, make_user, db):
    client.patch(_d(desk), headers=auth(author), json={"digest": "daily"})
    now = utcnow()
    _ask(client, desk, make_user("A"), "Which rotor?")
    assert queue.send_due_digests(db, now) == 1
    _ask(client, desk, make_user("B"), "Which rotor two?")
    assert queue.send_due_digests(db, now + timedelta(hours=5)) == 0
    client.patch(_d(desk), headers=auth(author), json={"away": True})
    assert queue.send_due_digests(db, now + timedelta(hours=25)) == 0
    client.patch(_d(desk), headers=auth(author), json={"away": False})  # coming back tells them at once
    assert queue.send_due_digests(db, now + timedelta(hours=50)) == 0


def test_job_is_registered():
    from agora.jobs import REGISTRY
    assert REGISTRY["frontdesk.send_due_digests"][0] == "agora.modules.frontdesk.queue:send_due_digests"


# ---- readers' tokens, taking back, reports, moderators
def test_visitor_takes_a_question_back(client, desk, db):
    q = _ask(client, desk, None, "Which rotor?").json()
    url = f"/v1/frontdesk/public/{desk['slug']}/questions/{q['question_id']}/withdraw"
    assert client.post(url, json={"asker_token": "guess"}).status_code == 404
    assert client.post(url, json={"asker_token": q["asker_token"]}).json() == {"withdrawn": True}
    assert db.scalar(select(DeskQuestion)) is None


def test_reports_do_not_reveal_unpublished_questions(client, author, desk, make_user, db):
    from agora.modules.moderation.models import Report
    asker, nosy = make_user("A"), make_user("Nosy")
    q = _ask(client, desk, asker, "Which rotor?").json()["question_id"]
    url = f"/v1/frontdesk/public/{desk['slug']}/report"
    real, fake = (client.post(url, json={"reason": "spam", "question_id": i}, headers=auth(nosy)) for i in (q, "nope"))
    assert real.status_code == fake.status_code == 404 and real.text == fake.text
    # the desk reports it: moderators get the text and the account, the desk still does not
    r = client.post(_d(desk, f"/questions/{q}/report"), headers=auth(author), json={"reason": "harassment", "details": "rude"})
    assert r.status_code == 201 and asker.id not in r.text
    rep = db.scalar(select(Report))
    assert rep.target_user_id == asker.id and rep.reason == "harassment" and "Which rotor?" in rep.details


def test_moderators_cannot_decide_about_their_own_desk(client, make_user, db):
    u = make_user("ModOwner")
    d = client.post("/v1/frontdesk/desks", json={"identifier": DOI}, headers=auth(u)).json()
    assert client.post(_d(d, "/verify"), headers=auth(u, "moderator")).status_code == 403
    assert client.post(_d(d, "/verify"), headers=auth(make_user("M"), "moderator")).json()["status"] == "active"
    assert [n["user_id"] for n in notices(db) if n["kind"] == "frontdesk.desk"] == [u.id]


def test_a_taken_down_desk_cannot_be_closed_and_reopened(client, author, desk, make_user):
    client.post(_d(desk, "/takedown"), json={"reason": "x"}, headers=auth(make_user("M"), "moderator"))
    assert client.delete(_d(desk), headers=auth(author)).status_code == 409
    assert client.post("/v1/frontdesk/desks", json={"identifier": DOI}, headers=auth(author)).status_code == 409


def test_outcomes_are_counts_only(client, author, desk, make_user):
    _ask(client, desk, make_user("A"), "Which rotor?")
    assert client.get("/v1/frontdesk/staff/outcomes", headers=auth(author)).status_code == 403
    r = client.get("/v1/frontdesk/staff/outcomes", headers=auth(make_user("M"), "moderator")).json()
    assert r["asked"] == 1 and r["still_waiting"] == 1 and all(isinstance(v, int) for v in r.values())


# ---- data rights
def test_leaving_removes_what_the_member_asked(client, author, desk, make_user, db):
    asker = make_user("A")
    kept, gone = (_ask(client, desk, asker, t).json()["question_id"] for t in ("Which rotor?", "Which buffer?"))
    client.post(_d(desk, f"/questions/{kept}/answer"), headers=auth(author), json={"text": "JA-20", "publish": True})
    exp = fd_api.export_user_data(db, asker.id)
    assert {q["text"] for q in exp["questions_asked"]} == {"Which rotor?", "Which buffer?"}
    assert asker.id not in str(fd_api.export_user_data(db, author.id))
    events.publish(db, "user.deleted", {"user_id": asker.id})
    db.expire_all()
    assert db.get(DeskQuestion, gone) is None and db.get(DeskQuestion, kept).asker_id is None


def test_closing_a_desk_deletes_everything(client, author, desk, make_user, db):
    add_note(client, author, desk, *GAS)
    _ask(client, desk, make_user("A"), "Which rotor?")
    assert client.delete(_d(desk), headers=auth(author)).json() == {"deleted": True}
    assert all(db.scalar(select(m)) is None for m in (Desk, DeskNote, DeskQuestion))
    assert client.post("/v1/frontdesk/desks", json={"identifier": DOI}, headers=auth(author)).status_code == 201


def test_page_cache_is_short_and_private_answers_are_never_cached(client, author, desk, make_user):
    page = client.get(f"/v1/frontdesk/public/{desk['slug']}")
    assert "s-maxage=60" in page.headers["cache-control"] and "Origin" in page.headers["vary"]
    q = _ask(client, desk, None, "Which rotor?")
    poll = client.get(f"/v1/frontdesk/public/{desk['slug']}/questions/{q.json()['question_id']}", headers={"X-Asker-Token": q.json()["asker_token"]})
    assert q.headers["cache-control"] == poll.headers["cache-control"] == "no-store"


def test_one_question_is_for_the_desks_staff_only(client, author, desk, make_user):
    r = client.post(f"/v1/frontdesk/desks/{desk['id']}/ask", json={"text": "Which buffer?"}, headers=auth(make_user("R")))
    url = f"/v1/frontdesk/desks/{desk['id']}/questions/{r.json()['question_id']}"
    assert client.get(url, headers=auth(author)).json()["text"] == "Which buffer?"
    assert client.get(url, headers=auth(make_user("Other"))).status_code in (403, 404)
