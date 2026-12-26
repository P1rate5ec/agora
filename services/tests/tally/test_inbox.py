"""The answering side: who may see and decide, the draft, private notes, group settings, reports."""
from datetime import UTC

import pytest
from sqlalchemy import select

from agora.core import groups as cg
from agora.core.models import Group
from agora.modules.agents import api as agents
from agora.modules.moderation.models import Report
from agora.modules.tally import service, wording
from agora.modules.tally.models import TallyAnswer, TallyDelivery
from tests.conftest import auth

from .helpers import COUNT, FAILED, ask, group, inbox, old, respond, tick, view, world


def test_one_final_decision_but_silence_can_be_changed(client, db, make_user):
    asker, members, gids = world(db, make_user, n=1)
    ask(client, db, asker)
    assert respond(client, members[0], gids[0], choice="silent")["can_decide"] is True
    respond(client, members[0], gids[0], expect=409, choice="silent")
    assert respond(client, members[0], gids[0], **COUNT)["can_decide"] is False
    respond(client, members[0], gids[0], expect=409, **COUNT)
    respond(client, members[0], gids[0], expect=409, choice="silent")
    assert len(db.scalars(select(TallyAnswer)).all()) == 1


def test_the_loser_of_a_race_adds_no_answer(client, db, make_user, monkeypatch):
    """Two members decide at once: the second read the row while it was still waiting."""
    from agora.modules.tally import inbox as mod

    asker, members, gids = world(db, make_user, n=1)
    second = make_user("Second")
    cg.add_member(db, gids[0], second.id)
    db.commit()
    old(db, gids[0])
    ask(client, db, asker)
    did = inbox(client, members[0], gids[0])[0]["id"]
    real, raced = mod.rules.lock_question, []

    def lock(session, qid):
        if not raced:
            raced.append(1)
            mod.respond(session, did, second.id, "count")
        return real(session, qid)

    monkeypatch.setattr(mod.rules, "lock_question", lock)
    with pytest.raises(Exception) as err:
        mod.respond(db, did, members[0].id, "count")
    assert getattr(err.value, "status_code", None) == 409
    assert len(db.scalars(select(TallyAnswer)).all()) == 1


def test_a_person_counts_once_over_all_their_groups(client, db, make_user):
    asker, members, gids = world(db, make_user, n=1)
    extra = [group(db, f"Extra {i}", members[0]) for i in range(2)]
    ask(client, db, asker)
    respond(client, members[0], gids[0], **COUNT)
    out = respond(client, members[0], extra[0], expect=409, **COUNT)
    assert "each person counts once" in out["detail"]
    assert inbox(client, members[0], extra[0])[0]["status"] == "pending"  # a colleague can still answer
    respond(client, members[0], extra[1], choice="silent")
    assert len(db.scalars(select(TallyAnswer)).all()) == 1


def test_joining_a_group_shows_nothing_from_before_and_the_asker_never_sees_the_item(client, db, make_user):
    asker, members, gids = world(db, make_user, n=4)
    qid = ask(client, db, asker)
    did = inbox(client, members[0], gids[0])[0]["id"]
    late = make_user("Late")
    cg.add_member(db, gids[0], late.id)
    cg.add_member(db, gids[0], asker.id)
    db.commit()
    assert inbox(client, late, gids[0]) == []
    assert client.post(f"/v1/tally/inbox/{did}/respond", json=COUNT, headers=auth(late)).status_code == 404
    old(db, gids[0])  # even if the asker had been there all along
    assert inbox(client, asker, gids[0]) == []
    assert client.post(f"/v1/tally/inbox/{did}/respond", json=COUNT, headers=auth(asker)).status_code == 404
    waiting = {g["group_id"]: g["waiting"] for g in client.get("/v1/tally/groups", headers=auth(asker)).json()}
    assert waiting == {gids[0]: 0}
    # The group the asker joined still sees it (nothing tells them who asked), but its answer is left out.
    respond(client, members[0], gids[0], **FAILED)
    for i in (1, 2):
        respond(client, members[i], gids[i], **COUNT)
    tick(db, 2)
    assert view(client, asker, qid)["released"] is False
    respond(client, members[3], gids[3], **COUNT)
    tick(db, 4)
    assert view(client, asker, qid)["responded"] == 3 and view(client, asker, qid)["tried"] == 0


def test_rows_never_say_when_a_group_answered(client, db, make_user):
    asker, members, gids = world(db, make_user, n=1)
    qid = ask(client, db, asker)
    respond(client, members[0], gids[0], **COUNT)
    d = db.scalars(select(TallyDelivery)).one()
    db.refresh(d)
    asked = db.get(service.TallyQuestion, qid).created_at.replace(tzinfo=UTC)
    assert d.updated_at.replace(tzinfo=UTC) == asked
    assert set(TallyAnswer.__table__.columns.keys()) == {"id", "question_id", "kind", "tried", "outcome", "note"}


def test_outsiders_ex_members_and_agents(client, db, make_user):
    asker, members, gids = world(db, make_user, n=2)
    leaver, bot = make_user("Leaver"), make_user("Bot", is_agent=True)
    for u in (leaver, bot):
        cg.add_member(db, gids[0], u.id)
    old(db, gids[0])
    ask(client, db, asker)
    did = inbox(client, leaver, gids[0])[0]["id"]
    note = client.post(f"/v1/tally/groups/{gids[0]}/notes", json={"text": "mine"}, headers=auth(leaver)).json()
    cg.remove_member(db, gids[0], leaver.id)
    db.commit()
    for who in (leaver, members[1]):
        h = auth(who)
        for method, path, body in (
                ("POST", f"/inbox/{did}/respond", COUNT), ("POST", f"/inbox/{did}/draft", None),
                ("POST", f"/inbox/{did}/report", {"reason": "spam"}), ("POST", f"/inbox/{did}/check-wording", {"text": "x"}),
                ("PUT", f"/notes/{note['id']}", {"text": "y"}), ("DELETE", f"/notes/{note['id']}", None)):
            got = client.request(method, f"/v1/tally{path}", json=body, headers=h)
            missing = client.request(method, f"/v1/tally{path}".replace(did, "nope").replace(note["id"], "nope"), json=body, headers=h)
            assert got.status_code == missing.status_code == 404 and got.json() == missing.json(), path
        for path in ("inbox", "notes", "settings"):
            assert client.get(f"/v1/tally/groups/{gids[0]}/{path}", headers=h).status_code == 403
        assert client.post(f"/v1/tally/groups/{gids[0]}/notes", json={"text": "x"}, headers=h).status_code == 403
        assert client.put(f"/v1/tally/groups/{gids[0]}/settings", json={}, headers=h).status_code == 403
    # An AI member reads only what the group lets AI read, and never decides or writes.
    b = auth(bot)
    client.post(f"/v1/tally/groups/{gids[0]}/notes", json={"text": "not for AI", "ai_ok": False}, headers=auth(members[0]))
    assert [n["text"] for n in client.get(f"/v1/tally/groups/{gids[0]}/notes", headers=b).json()] == ["mine"]
    assert client.post(f"/v1/tally/inbox/{did}/respond", json=COUNT, headers=b).status_code == 403
    assert client.post(f"/v1/tally/groups/{gids[0]}/notes", json={"text": "x"}, headers=b).status_code == 403
    db.get(Group, gids[0]).ai_policy = "humans_only"
    db.commit()
    for path in ("inbox", "notes", "settings"):
        assert client.get(f"/v1/tally/groups/{gids[0]}/{path}", headers=b).status_code == 403


def test_answer_notes_cannot_give_the_group_away(client, db, make_user):
    asker, members, gids = world(db, make_user, n=1)
    db.get(Group, gids[0]).name = "Kelp Forest Lab"
    db.commit()
    ask(client, db, asker)
    for bad in ("write to me@example.org", "see https://example.org/us", "call +1 514 555 0100 now", "ask @kelplab"):
        out = respond(client, members[0], gids[0], expect=400, **FAILED, note=bad)
        assert "tell the asker who you are" in out["detail"]
    did = inbox(client, members[0], gids[0])[0]["id"]
    warned = client.post(f"/v1/tally/inbox/{did}/check-wording", headers=auth(members[0]),
                         json={"text": "At the kelp forest lab, Member Number0 saw this fail"}).json()["warnings"]
    assert [w["code"] for w in warned] == ["own_group", "member"]
    respond(client, members[0], gids[0], expect=409, **FAILED, note="We at Kelp Forest Lab failed")
    respond(client, members[0], gids[0], **FAILED, note="We at Kelp Forest Lab failed", wording_ok=True)


def test_bad_answers_are_refused(client, db, make_user):
    asker, members, gids = world(db, make_user, n=1)
    ask(client, db, asker)
    for body in ({"choice": "maybe"}, {"choice": "answer"}, {"choice": "answer", "tried": True},
                 {"choice": "answer", "tried": True, "outcome": "great"}):
        respond(client, members[0], gids[0], expect=400, **body)
    respond(client, members[0], gids[0], choice="answer", tried=False, outcome="worked")
    a = db.scalars(select(TallyAnswer)).one()
    assert a.tried is False and a.outcome is None


def test_ai_draft_says_what_happened(client, db, make_user, fake_llm, monkeypatch):
    asker, members, gids = world(db, make_user, n=1)
    m, gid = members[0], gids[0]
    ask(client, db, asker)
    did = inbox(client, m, gid)[0]["id"]
    draft = lambda: client.post(f"/v1/tally/inbox/{did}/draft", headers=auth(m)).json()
    text = "We ran the western blot antibody protocol; failed twice"
    client.post(f"/v1/tally/groups/{gid}/notes", json={"text": text, "ai_ok": False}, headers=auth(m))
    out = draft()  # the writer did not agree to AI reading it
    assert out["ai_draft"] is None and out["draft_state"] == "no_notes" and fake_llm.calls == []
    client.post(f"/v1/tally/groups/{gid}/notes", json={"text": text, "ai_ok": True}, headers=auth(m))

    def over_budget(*_a, **_k):
        from fastapi import HTTPException

        raise HTTPException(status_code=429, detail="budget")

    def broken(*_a, **kw):
        assert kw["confidential"] is True
        raise RuntimeError("model down")

    real = agents.ask_llm
    for fail, state in ((over_budget, "limit"), (broken, "unavailable")):
        monkeypatch.setattr(agents, "ask_llm", fail)
        out = draft()
        assert out["draft_state"] == state and out["ai_draft"] is None and out["draft_message"]
    monkeypatch.setattr(agents, "ask_llm", real)
    fake_llm.responses.append("Your notes say you tried it and it failed twice.")
    out = draft()
    assert out["draft_state"] == "ready" and out["ai_draft"].startswith("Your notes say") and out["ai_label"]
    call = fake_llm.calls[-1]
    assert "frozen tissue" not in call["system"] and "failed twice" not in call["system"]
    db.get(Group, gid).ai_policy = "humans_only"
    db.commit()
    assert draft()["draft_state"] == "ai_off"
    respond(client, m, gid, **COUNT)
    assert inbox(client, m, gid)[0]["ai_draft"] is None  # not kept once decided
    assert client.post(f"/v1/tally/inbox/{did}/draft", headers=auth(m)).status_code == 409


def test_notes_edit_delete_and_pages(client, db, make_user, monkeypatch):
    _, members, gids = world(db, make_user, n=1)
    admin, gid = members[0], gids[0]
    writer, other = make_user("Writer"), make_user("Other")
    for u in (writer, other):
        cg.add_member(db, gid, u.id)
    db.commit()
    url = f"/v1/tally/groups/{gid}/notes"
    n = client.post(url, json={"text": " first "}, headers=auth(writer)).json()
    assert n["text"] == "first" and n["ai_ok"] is True and n["author_name"] == "Writer"  # this group lets AI read
    assert client.put(f"/v1/tally/notes/{n['id']}", json={"text": "x"}, headers=auth(admin)).status_code == 403
    assert client.delete(f"/v1/tally/notes/{n['id']}", headers=auth(other)).status_code == 403
    e = client.put(f"/v1/tally/notes/{n['id']}", json={"text": "better", "ai_ok": False}, headers=auth(writer)).json()
    assert e["text"] == "better" and e["ai_ok"] is False
    assert client.post(url, json={"text": "   "}, headers=auth(writer)).status_code == 400
    client.post(url, json={"text": "second"}, headers=auth(other))
    assert [x["text"] for x in client.get(f"{url}?limit=1", headers=auth(admin)).json()] == ["second"]
    assert [x["text"] for x in client.get(f"{url}?limit=1&offset=1", headers=auth(admin)).json()] == ["better"]
    assert client.get(f"{url}?limit=1000", headers=auth(admin)).status_code == 422
    monkeypatch.setattr(service.rules, "MAX_NOTES", 2)
    assert client.post(url, json={"text": "third"}, headers=auth(other)).status_code == 409
    assert client.delete(f"/v1/tally/notes/{n['id']}", headers=auth(admin)).status_code == 200
    db.get(Group, gid).ai_policy = "humans_only"
    db.commit()
    assert client.post(url, json={"text": "fourth"}, headers=auth(other)).json()["ai_ok"] is False


def test_settings_opt_out_drops_waiting_questions(client, db, make_user):
    asker, members, gids = world(db, make_user, n=1)
    plain = make_user("Plain")
    cg.add_member(db, gids[0], plain.id)
    old(db, gids[0])
    ask(client, db, asker)
    url = f"/v1/tally/groups/{gids[0]}/settings"
    assert client.get(url, headers=auth(plain)).json()["can_edit"] is False
    assert client.put(url, json={"opted_out": True}, headers=auth(plain)).status_code == 403
    mine = lambda: client.get("/v1/tally/groups", headers=auth(plain)).json()[0]
    assert mine()["waiting"] == 1 and mine()["name"] == "Lab 0" and mine()["is_admin"] is False
    out = client.put(url, json={"opted_out": True, "topics": [" blots ", "", "blots"]}, headers=auth(members[0])).json()
    assert out["opted_out"] is True and out["topics"] == ["blots"]
    assert inbox(client, plain, gids[0]) == [] and mine()["waiting"] == 0 and mine()["opted_out"] is True


def test_report_reaches_moderators_without_naming_the_asker(client, db, make_user):
    asker, members, gids = world(db, make_user, n=1)
    qid = ask(client, db, asker)
    did = inbox(client, members[0], gids[0])[0]["id"]
    url = f"/v1/tally/inbox/{did}/report"
    assert client.post(url, json={"reason": "nonsense"}, headers=auth(members[0])).status_code == 400
    r = client.post(url, json={"reason": "harassment", "details": "aimed at a lab"}, headers=auth(members[0]))
    assert r.status_code == 200 and r.json() == {"reported": True}
    rep = db.scalars(select(Report)).one()
    assert rep.target_user_id == asker.id and qid in rep.target_id and rep.reporter_id is None
    assert gids[0] not in rep.details and members[0].id not in rep.details
    assert client.post(url, json={"reason": "harassment"}, headers=auth(members[0])).status_code == 409


def test_wording_module_flags_only_whole_names():
    assert wording._has("the kelp lab saw it", "Kelp Lab") and not wording._has("skelp labs", "Kelp Lab")
