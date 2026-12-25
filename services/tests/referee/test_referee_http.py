"""The whole life of a check over HTTP, who may do what, and every way it can end without leaving a secret behind."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text

from agora.core import crypto, events
from agora.core.groups import add_member, create_group
from agora.core.ids import utcnow
from agora.modules.moderation import service as mod
from agora.modules.notifications.models import NotificationItem as Notification
from agora.modules.referee import api, runner, service
from agora.modules.referee.models import RefereeAudit, RefereeSecret, RefereeSession
from agora.modules.referee.screening import screen_question
from tests.conftest import auth

Q = ["Do our ideas overlap?"]
S = "/v1/referee/sessions"


@pytest.fixture(autouse=True)
def _keys():
    runner.set_runner(None)
    crypto.set_key_service(ks := crypto.InMemoryKeyService())
    yield ks
    runner.set_runner(None)
    crypto.set_key_service(None)


def U(u):
    return {"kind": "user", "id": u.id}


def G(g):
    return {"kind": "group", "id": g.id}


def start(client, a, b, pa=None, pb=None, **kw):
    return client.post(S, headers=auth(a), json={"party_a": pa or U(a), "party_b": pb or U(b), "questions": Q, **kw})


def agreed(client, db, make_user):
    a, b = make_user("Ann"), make_user("Ben")
    db.commit()
    sid = start(client, a, b).json()["session_id"]
    assert client.post(f"{S}/{sid}/approve", json={"version": 1}, headers=auth(b)).json()["status"] == "approved"
    return a, b, sid


def give(client, sid, u, content):
    return client.post(f"{S}/{sid}/secret", json={"content": content}, headers=auth(u))


def everything(db) -> str:
    return "".join(str(db.execute(text(f"SELECT * FROM {t.name}")).fetchall())
                   for t in RefereeSession.metadata.sorted_tables if t.name != "events_log")


def kinds(db, u):
    return [n.kind for n in db.scalars(select(Notification).where(Notification.user_id == u.id))]


def test_whole_life_with_turns_names_and_nothing_left(client, db, make_user, fake_llm, _keys, caplog):
    a, b = make_user("Ann"), make_user("Ben")
    db.commit()
    r = start(client, a, b, purpose="Before we share drafts")
    v = r.json()
    sid = v["session_id"]
    assert v["party_b"]["name"] == "Ben" and v["waiting_for"] == ["b"] and not v["your_turn"] and v["expires_at"]
    vb = client.get(S, headers=auth(b)).json()[0]
    assert vb["your_turn"] and vb["your_side"] == "b" and vb["can_cancel"]
    client.post(f"{S}/{sid}/approve", json={"version": 1}, headers=auth(b))
    assert give(client, sid, a, "SENTINEL-A lattice folding").json()["waiting_for"] == ["b"]
    fake_llm.responses.append('{"q1": "yes"}')
    done = give(client, sid, b, "SENTINEL-B lattice folding").json()
    assert done["status"] == "done" and done["answers"] == {"q1": "yes"} and done["expires_at"] is None
    assert client.get(f"{S}/{sid}", headers=auth(a)).json()["answers"] == {"q1": "yes"}
    assert "SENTINEL" not in everything(db) and "SENTINEL" not in caplog.text and not _keys.keys
    assert {"referee.agreed", "referee.answered"} <= set(kinds(db, a)) and "referee.waiting" in kinds(db, b)


def test_neither_side_learns_the_others_hash_or_timing(client, db, make_user, fake_llm):
    a, b, sid = agreed(client, db, make_user)
    give(client, sid, b, "text of ben")
    sha_b = db.scalar(select(RefereeSecret.sha256).where(RefereeSecret.side == "b"))
    log = client.get(f"{S}/{sid}/audit", headers=auth(a))
    assert "secret_submitted" not in log.text and b.id not in log.text and a.id not in log.text
    assert {x["by"] for x in log.json()} <= {"you", "other_side", "referee"}
    fake_llm.responses.append('{"q1": "no"}')
    give(client, sid, a, "text of ann")
    from agora.modules.seal.models import Seal

    kept = [s for s in db.scalars(select(Seal).where(Seal.owner_id == a.id))]
    assert kept and all(sha_b not in json.dumps([s.meta, s.sha256]) for s in kept)
    assert sha_b not in client.get(f"{S}/{sid}", headers=auth(a)).text


def test_expiry_erases_and_tells_both(client, db, make_user, _keys):
    a, b, sid = agreed(client, db, make_user)
    give(client, sid, a, "SENTINEL-A")
    db.get(RefereeSession, sid).expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert give(client, sid, b, "late").status_code == 409
    assert api.expire_due(db) == 1 and api.expire_due(db) == 0
    db.commit()
    assert client.get(f"{S}/{sid}", headers=auth(b)).json()["status"] == "expired"
    assert not _keys.keys and "referee.expired" in kinds(db, a) and "referee.expired" in kinds(db, b)
    assert db.scalar(select(RefereeSecret.ciphertext)) is None


def test_opening_an_overdue_check_erases_it_without_the_job(client, db, make_user, _keys):
    a, _b, sid = agreed(client, db, make_user)
    s = db.get(RefereeSession, sid)
    s.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert client.get(f"{S}/{sid}", headers=auth(a)).json()["status"] == "expired" and not _keys.keys


def test_old_rows_without_a_deadline_still_expire(client, db, make_user):
    _a, _b, _sid = agreed(client, db, make_user)
    db.execute(text("UPDATE referee_sessions SET expires_at=NULL, updated_at='2020-01-01 00:00:00'"))
    db.commit()
    assert api.expire_due(db) == 1


@pytest.mark.parametrize("event", ["user.deleted", "user.banned", "moderation.blocked"])
def test_leaving_or_blocking_erases_a_waiting_secret(client, db, make_user, _keys, event):
    a, b, sid = agreed(client, db, make_user)
    give(client, sid, a, "SENTINEL-A")
    if event == "moderation.blocked":
        mod.block(db, a.id, b.id)
        db.commit()
    else:
        events.publish(db, event, {"user_id": a.id})
        db.commit()
    v = client.get(f"{S}/{sid}", headers=auth(b)).json()
    assert v["status"] == "cancelled" and not _keys.keys
    log = client.get(f"{S}/{sid}/audit", headers=auth(b)).text
    assert "block" not in log.lower() and "ban" not in log.lower() and "left" not in log
    assert db.scalar(select(RefereeSecret.ciphertext)) is None


def test_deleted_account_leaves_no_id_and_export_covers_it(client, db, make_user, fake_llm):
    a, b, sid = agreed(client, db, make_user)
    give(client, sid, a, "alpha beta")
    fake_llm.responses.append('{"q1": "yes"}')
    give(client, sid, b, "gamma")
    ex = api.export_user_data(db, a.id)
    assert ex["sessions"][0]["answers"] == {"q1": "yes"} and ex["submitted"] and not ex["submitted"][0]["still_held"]
    assert ex["actions"] and api.export_user_data(db, b.id)["submitted"][0]["sha256"] != ex["submitted"][0]["sha256"]
    api.delete_user_data(db, a.id)
    db.commit()
    for t in ("referee_sessions", "referee_secrets", "referee_audit"):
        assert a.id not in str(db.execute(text(f"SELECT * FROM {t}")).fetchall()), t
    v = client.get(f"{S}/{sid}", headers=auth(b)).json()
    assert v["answers"] == {"q1": "yes"} and v["party_a"]["name"] == "Deleted member"
    api.delete_user_data(db, b.id)
    assert not db.scalars(select(RefereeSession)).all() and not db.scalars(select(RefereeAudit)).all()


def test_archived_group_closes_and_cannot_be_asked(client, db, make_user, _keys):
    a, b = make_user(), make_user()
    ga, gb = create_group(db, "A", a.id), create_group(db, "B", b.id)
    db.commit()
    sid = start(client, a, b, G(ga), G(gb)).json()["session_id"]
    client.post(f"{S}/{sid}/approve", json={"version": 1}, headers=auth(b))
    gb.status = "archived"
    events.publish(db, "group.archived", {"group_id": gb.id})
    db.commit()
    assert client.get(f"{S}/{sid}", headers=auth(a)).json()["status"] == "cancelled" and not _keys.keys
    assert start(client, a, b, G(ga), G(gb)).status_code == 404


def test_private_group_name_hidden_until_it_takes_part(client, db, make_user):
    a, b, m = make_user(), make_user(), make_user()
    gb = create_group(db, "Hush hush", b.id)
    add_member(db, gb.id, m.id)
    db.commit()
    r = start(client, a, b, None, G(gb))
    sid = r.json()["session_id"]
    assert "Hush" not in r.text and "Hush" in client.get(f"{S}/{sid}", headers=auth(m)).text
    v = client.get(f"{S}/{sid}", headers=auth(m)).json()
    assert not v["can_act"] and not v["your_turn"] and v["waiting_for"] == ["b"]
    for path, body in (("approve", {"version": 1}), ("secret", {"content": "x"}), ("cancel", None)):
        assert client.post(f"{S}/{sid}/{path}", json=body, headers=auth(m)).status_code == 403
    client.post(f"{S}/{sid}/approve", json={"version": 1}, headers=auth(b))
    assert "Hush" in client.get(f"{S}/{sid}", headers=auth(a)).text


def test_outsider_and_agent_get_nothing(client, db, make_user):
    a, b, sid = agreed(client, db, make_user)
    x, bot = make_user(), make_user(is_agent=True)
    db.commit()
    for u in (x, bot):
        for m, p, body in (("get", "", None), ("get", "/audit", None), ("post", "/approve", {"version": 1}),
                           ("post", "/secret", {"content": "x"}), ("post", "/cancel", None),
                           ("put", "/questions", {"questions": Q})):
            kw = {"json": body} if body else {}
            assert getattr(client, m)(f"{S}/{sid}{p}", headers=auth(u), **kw).status_code in (403, 404), (m, p)
    assert start(client, bot, b).status_code == 403
    assert start(client, a, bot).status_code == 404


def test_a_block_is_never_named(client, db, make_user):
    a, b, admin = make_user(), make_user(), make_user()
    g = create_group(db, "G", admin.id)
    mod.block(db, b.id, a.id)
    mod.block(db, admin.id, a.id)
    db.commit()
    person, group = start(client, a, b), start(client, a, b, None, G(g))
    assert person.status_code == 404 and group.status_code == 409
    assert "block" not in (person.text + group.text).lower()


def test_one_open_check_per_pair_and_no_hat_changing(client, db, make_user, fake_llm):
    a, b, sid = agreed(client, db, make_user)
    assert start(client, a, b).status_code == 409 and start(client, b, a).status_code == 409
    fake_llm.responses.append('{"q1": "yes"}')
    give(client, sid, a, "one")
    give(client, sid, b, "two")
    mine = create_group(db, "Mine", a.id)
    db.commit()
    assert start(client, a, b, G(mine)).status_code == 429  # same person, other hat


def test_cooldown_checked_again_at_agreement(client, db, make_user, fake_llm):
    a, b = make_user(), make_user()
    mine = create_group(db, "Mine", a.id)
    db.commit()
    one, two = start(client, a, b).json()["session_id"], start(client, a, b, G(mine)).json()["session_id"]
    client.post(f"{S}/{one}/approve", json={"version": 1}, headers=auth(b))
    fake_llm.responses.append('{"q1": "yes"}')
    give(client, one, a, "one")
    give(client, one, b, "two")
    assert client.post(f"{S}/{two}/approve", json={"version": 1}, headers=auth(b)).status_code == 429


def test_blank_or_too_long_text_is_refused_not_cut(client, db, make_user):
    a, _b, sid = agreed(client, db, make_user)
    assert give(client, sid, a, "  \n\t ").status_code == 400
    r = give(client, sid, a, "SENTINEL " * 8000)  # 72,000: more than the hosted reader takes
    assert r.status_code == 400 and "SENTINEL" not in r.text
    assert client.get(f"{S}/{sid}", headers=auth(a)).json()["secrets_submitted"] == []


def test_paused_or_over_budget_uses_nothing_up(client, db, make_user, fake_llm, _keys):
    class Busy:
        name = "busy"

        def run(self, *a):
            raise HTTPException(status_code=429, detail="budget")

    a, b, sid = agreed(client, db, make_user)
    give(client, sid, a, "one")
    runner.set_runner(Busy())
    assert give(client, sid, b, "two").status_code == 429
    db.expire_all()
    v = client.get(f"{S}/{sid}", headers=auth(b)).json()
    assert v["status"] == "approved" and v["secrets_submitted"] == ["a"] and _keys.keys
    runner.set_runner(None)
    fake_llm.responses.append('{"q1": "yes"}')
    assert give(client, sid, b, "two").json()["answers"] == {"q1": "yes"}


def test_lost_key_closes_instead_of_staying_stuck(client, db, make_user, _keys):
    a, _b, sid = agreed(client, db, make_user)
    _keys.keys.clear()
    r = give(client, sid, a, "SENTINEL")
    assert r.status_code == 200 and r.json()["status"] == "cancelled" and "SENTINEL" not in everything(db)


def test_key_service_down_is_said_plainly(client, db, make_user):
    a, b = make_user(), make_user()
    db.commit()
    sid = start(client, a, b).json()["session_id"]

    class Down(crypto.InMemoryKeyService):
        def create_key(self):
            raise crypto.KeyServiceError("vault at 10.0.0.1 refused")

    crypto.set_key_service(Down())
    r = client.post(f"{S}/{sid}/approve", json={"version": 1}, headers=auth(b))
    assert r.status_code == 503 and "10.0.0.1" not in r.text


def test_works_and_erases_with_the_seal_module_off(client, db, make_user, fake_llm, monkeypatch, _keys):
    from agora.modules.seal import api as seal_api

    def off(*a, **k):
        raise HTTPException(status_code=403, detail="not available")

    monkeypatch.setattr(seal_api, "seal_hash", off)
    monkeypatch.setattr(seal_api, "seal_payload", off)
    a, b, sid = agreed(client, db, make_user)
    give(client, sid, a, "one")
    fake_llm.responses.append('{"q1": "yes"}')
    v = give(client, sid, b, "two").json()
    assert v["status"] == "done" and v["erasure_seal_id"] is None and v["erased_at"] and not _keys.keys


def test_run_check_failure_leaves_no_key(db, make_user, _keys):
    class Busy:
        name = "busy"

        def run(self, *a):
            raise HTTPException(status_code=503, detail="paused")

    runner.set_runner(Busy())
    a, b = make_user(), make_user()
    with pytest.raises(HTTPException):
        api.run_check(db, U(a), U(b), Q, "x", "y", a.id, "escrow", "d1")
    assert not _keys.keys
    for bad in ({"origin": "x" * 33}, {"origin_ref": "r" * 65}):
        with pytest.raises(HTTPException) as e:
            api.run_check(db, U(a), U(b), Q, "x", "y", a.id, **{"origin": "escrow", "origin_ref": "d", **bad})
        assert e.value.status_code == 400


def test_outside_dev_a_stand_in_is_never_used(client, db, make_user, monkeypatch):
    from agora.core import config

    a, b = make_user(), make_user()
    db.commit()
    assert client.get("/v1/referee/info", headers=auth(a)).json()["where"] == "demo"
    monkeypatch.setattr(config, "get_settings", lambda: config.Settings(env="production"))
    info = client.get("/v1/referee/info", headers=auth(a)).json()
    assert info["available"] is False and "not set up" in info["text"]
    assert start(client, a, b).status_code == 503
    monkeypatch.setenv("AGORA_REFEREE_RUNNER", "ground")  # asked for the sealed box, but no container provider
    assert start(client, a, b).status_code == 503
    monkeypatch.setenv("AGORA_REFEREE_RUNNER", "local")
    assert start(client, a, b).status_code == 200


def test_overlap_only_referee_warns_about_other_questions(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_REFEREE_RUNNER", "local")
    a = make_user()
    db.commit()
    r = client.post("/v1/referee/screen", headers=auth(a),
                    json={"questions": ["Do our ideas overlap?", "Is the budget enough?"]}).json()
    assert r["ok"] and list(r["notes"]) == ["q2"]


BAD = ["Is the value above fifty?", "Is the price at least $20?", "Does it cost over 1,000 euros?", "Is it equal to 7?",
       "Does your title begin with A?", "Does the name end in son?", 'Is it called "Zebra"?', "Is it called 'Zebra'?",
       "Do you m\u200bention the name?", "D\u043e our ideas overlap?", "Is the number between 10 and 20?",
       "Is the budget more than a million?", "Is it ≥ 5?", "Do\u202e our ideas overlap?", "Is x > ten?"]
GOOD = ["Do our ideas overlap?", "Do the two datasets overlap?", "Is there overlap between the two projects?",
        "Does the paper cover the same method?", "Do both projects use Schrödinger's equation?",
        "Have you already published this before the other side?", "Would the two plans conflict?"]


@pytest.mark.parametrize("q", BAD)
def test_screening_bypasses_are_closed(q):
    assert screen_question(q), q


@pytest.mark.parametrize("q", GOOD)
def test_ordinary_questions_pass(q):
    assert screen_question(q) == [], q


def test_same_question_twice_is_refused():
    assert not api.screen(["Do our ideas overlap?", "do  our ideas overlap?"])["ok"]


def test_edit_drops_the_old_key_and_tells_the_other_side(client, db, make_user, _keys):
    a, b, sid = agreed(client, db, make_user)
    v = client.put(f"{S}/{sid}/questions", json={"questions": ["Are the methods similar?"]}, headers=auth(a)).json()
    assert v["version"] == 2 and v["waiting_for"] == ["b"] and not _keys.keys and "referee.edited" in kinds(db, b)
    assert client.post(f"{S}/{sid}/approve", json={"version": 1}, headers=auth(b)).status_code == 409


def test_database_refuses_a_second_secret_for_a_side(db, make_user):
    from sqlalchemy.exc import IntegrityError

    db.add(RefereeSecret(session_id="s", side="a", submitted_by="u", sha256="0"))
    db.flush()
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(RefereeSecret(session_id="s", side="a", submitted_by="u", sha256="0"))
        db.flush()


def test_service_cancel_twice(db, make_user):
    a, b = make_user(), make_user()
    sid = api.propose_session(db, a.id, U(a), U(b), Q)["session_id"]
    service.cancel(db, sid, a.id)
    with pytest.raises(HTTPException):
        service.cancel(db, sid, a.id)


def test_a_purpose_that_cannot_be_stored_is_refused(client, make_user):
    a, b = make_user("A"), make_user("B")
    raw = json.dumps({"party_a": {"kind": "user", "id": a.id}, "party_b": {"kind": "user", "id": b.id},
                      "questions": ["Do our plans overlap?"], "purpose": "bad \ud800 text"})
    r = client.post("/v1/referee/sessions", content=raw, headers={**auth(a), "Content-Type": "application/json"})
    assert r.status_code in (400, 422), r.text
