from sqlalchemy import select

from agora.core import groups as cg
from agora.modules.handover.models import HandoverInterview, HandoverVersion
from tests.conftest import auth

from .helpers import BASE, begin, documents, draft, file, lab, say, view


def test_no_ai_call_without_consent_and_the_plain_document_is_organised(client, db, make_user, fake_llm):
    admin, leaver, gid = lab(db, make_user)
    iv = begin(client, leaver, gid)
    assert iv["ai"]["allowed"] is False and iv["progress"] == {"answered": 0, "total": 6}
    say(client, leaver, iv["id"], "The imaging pipeline is half done and needs a rerun")
    client.post(f"{BASE}/interviews/{iv['id']}/skip", json={}, headers=auth(leaver))
    say(client, leaver, iv["id"], "Rerun the alignment, then the statistics")
    d = draft(client, leaver, iv["id"])
    assert fake_llm.calls == [] and d["draft_by_ai"] is False
    assert d["draft"].startswith("# Handover for Zebrafish lab")
    assert "## Work in progress\n\nThe imaging pipeline" in d["draft"]
    assert "## Unfinished work and next steps\n\nRerun the alignment" in d["draft"]
    assert "## Not covered" in d["draft"] and "- Where things are" in d["draft"]
    assert d["filed"] is None and documents(client, admin, gid).json() == []


def test_consent_alone_is_not_enough(client, db, make_user, fake_llm):
    _, leaver, gid = lab(db, make_user)
    iv = begin(client, leaver, gid)
    r = client.put(f"{BASE}/interviews/{iv['id']}/ai", json={"use_ai": True}, headers=auth(leaver))
    assert r.json()["ai"]["available"] is False and "settings" in r.json()["ai"]["reason"]
    say(client, leaver, iv["id"], "A long enough answer about the whole project")
    d = draft(client, leaver, iv["id"])
    assert fake_llm.calls == [] and "from your answers" in d["ai_note"]


def test_a_group_that_keeps_ai_out_is_respected(client, db, make_user, fake_llm):
    _, leaver, gid = lab(db, make_user, policy="humans_only")
    client.put("/v1/agents/settings", json={"ai_opt_in": True}, headers=auth(leaver))
    iv = begin(client, leaver, gid)
    client.put(f"{BASE}/interviews/{iv['id']}/ai", json={"use_ai": True}, headers=auth(leaver))
    say(client, leaver, iv["id"], "A long enough answer about the whole project")
    assert draft(client, leaver, iv["id"])["draft_by_ai"] is False and fake_llm.calls == []


def test_answers_are_saved_and_resumed_and_a_double_press_is_refused(client, db, make_user):
    _, leaver, gid = lab(db, make_user)
    iid = begin(client, leaver, gid)["id"]
    r = client.put(f"{BASE}/interviews/{iid}/saved", json={"turn": 0, "text": "half a sent"}, headers=auth(leaver))
    assert r.status_code == 200
    assert view(client, leaver, iid)["saved_answer"] == "half a sent"
    assert begin(client, leaver, gid)["id"] == iid  # starting again resumes
    body = {"text": "done", "turn": 0}
    assert client.post(f"{BASE}/interviews/{iid}/answer", json=body, headers=auth(leaver)).status_code == 200
    assert client.post(f"{BASE}/interviews/{iid}/answer", json=body, headers=auth(leaver)).status_code == 409
    after = view(client, leaver, iid)
    assert after["saved_answer"] == "" and after["current"] == 1
    r = client.put(f"{BASE}/interviews/{iid}/turns/0", json={"text": "done, mostly"}, headers=auth(leaver))
    assert r.json()["turns"][0]["a"] == "done, mostly"
    r = client.put(f"{BASE}/interviews/{iid}/turns/1", json={"text": "x"}, headers=auth(leaver))
    assert r.status_code == 409  # not answered yet


def test_versions_edit_restore_and_file_only_what_was_read(client, db, make_user):
    admin, leaver, gid = lab(db, make_user)
    iid = begin(client, leaver, gid)["id"]
    say(client, leaver, iid, "Screen half done")
    first = draft(client, leaver, iid)
    url = f"{BASE}/interviews/{iid}/draft"
    r = client.put(url, json={"text": "Mine", "version": first["version"]}, headers=auth(leaver)).json()
    assert r["version"] == first["version"] + 1
    r = client.put(url, json={"text": "Mine, better", "version": r["version"]}, headers=auth(leaver)).json()
    assert r["version"] == first["version"] + 1  # further saves update the same "your edits" version
    assert client.put(url, json={"text": "stale", "version": 1}, headers=auth(leaver)).status_code == 409
    assert file(client, leaver, iid, version=1).status_code == 409
    assert documents(client, admin, gid).json() == []
    assert file(client, leaver, iid, version=r["version"]).status_code == 200
    # Later edits stay private until filed again.
    client.put(url, json={"text": "Second thoughts"}, headers=auth(leaver))
    assert documents(client, admin, gid).json()[0]["document"] == "Mine, better"
    assert documents(client, admin, gid).json()[0]["author"] == "Lee"
    old = client.post(f"{BASE}/interviews/{iid}/versions/1/restore", headers=auth(leaver)).json()
    assert old["draft"] == first["draft"]
    assert file(client, leaver, iid).status_code == 200
    assert documents(client, admin, gid).json()[0]["document"] == first["draft"]


def test_abusive_text_is_not_filed(client, db, make_user, monkeypatch):
    from agora.modules.moderation import api as moderation

    admin, leaver, gid = lab(db, make_user)
    iid = begin(client, leaver, gid)["id"]
    say(client, leaver, iid, "notes")
    draft(client, leaver, iid)
    monkeypatch.setattr(moderation, "check_text", lambda text: (False, ["wordlist:x"]))
    assert file(client, leaver, iid).status_code == 400
    assert documents(client, admin, gid).json() == []


def test_after_leaving_the_author_keeps_their_notes_and_can_file_but_sees_no_group_documents(client, db, make_user):
    admin, leaver, gid = lab(db, make_user)
    cg.remove_member(db, gid, leaver.id)
    db.commit()
    iid = client.get(f"{BASE}/interviews", headers=auth(leaver)).json()[0]["id"]
    say(client, leaver, iid, "Everything is on the shared drive")
    draft(client, leaver, iid)
    assert file(client, leaver, iid).status_code == 200
    assert documents(client, leaver, gid).status_code == 403
    doc = documents(client, admin, gid).json()[0]
    assert doc["can_remove"] is True
    r = client.delete(f"{BASE}/groups/{gid}/handovers/{iid}", headers=auth(leaver))  # the author takes it back
    assert r.status_code == 200 and documents(client, admin, gid).json() == []
    assert client.delete(f"{BASE}/interviews/{iid}", headers=auth(leaver)).status_code == 200
    assert client.get(f"{BASE}/interviews", headers=auth(leaver)).json() == []


def test_someone_banned_from_the_group_cannot_add_to_it(client, db, make_user, monkeypatch):
    from agora.modules.groups import api as groups

    _, leaver, gid = lab(db, make_user)
    iid = begin(client, leaver, gid)["id"]
    say(client, leaver, iid, "notes")
    draft(client, leaver, iid)
    monkeypatch.setattr(groups, "membership_state", lambda db, g, u: "banned")
    assert file(client, leaver, iid).status_code == 403


def test_admin_asks_a_member_and_never_sees_the_answers(client, db, make_user):
    admin, leaver, gid = lab(db, make_user)
    asked = begin(client, admin, gid, person=leaver.id)
    assert asked == {"requested": True, "person": "Lee"}
    iid = client.get(f"{BASE}/interviews", headers=auth(leaver)).json()[0]["id"]
    assert client.get(f"{BASE}/interviews/{iid}", headers=auth(admin)).status_code == 404
    outsider = make_user("Out")
    r = client.post(f"{BASE}/interviews", json={"group_id": gid, "person_id": outsider.id}, headers=auth(admin))
    assert r.status_code == 403
    r = client.post(f"{BASE}/interviews", json={"group_id": gid, "person_id": admin.id}, headers=auth(leaver))
    assert r.status_code == 403  # only admins ask others


def test_a_blocked_admin_gets_the_same_answer_and_nothing_is_created(client, db, make_user):
    admin, leaver, gid = lab(db, make_user)
    assert client.post(f"/v1/moderation/blocks/{admin.id}", headers=auth(leaver)).status_code == 201
    assert begin(client, admin, gid, person=leaver.id) == {"requested": True, "person": "Lee"}
    assert client.get(f"{BASE}/interviews", headers=auth(leaver)).json() == []


def test_export_and_account_deletion(client, db, make_user):
    from agora.core import events
    from agora.modules.handover import api

    _, leaver, gid = lab(db, make_user)
    iid = begin(client, leaver, gid)["id"]
    say(client, leaver, iid, "My private remark")
    draft(client, leaver, iid)
    out = api.export_user_data(db, leaver.id)
    assert out["handovers"][0]["answers"][0]["a"] == "My private remark" and out["handovers"][0]["versions"]
    events.publish(db, "user.deleted", {"user_id": leaver.id})
    db.commit()
    assert db.scalars(select(HandoverInterview)).all() == [] and db.scalars(select(HandoverVersion)).all() == []


def test_a_filed_document_survives_deletion_without_name_or_answers(client, db, make_user):
    from agora.core import events

    admin, leaver, gid = lab(db, make_user)
    iid = begin(client, leaver, gid)["id"]
    say(client, leaver, iid, "My private remark")
    draft(client, leaver, iid)
    client.put(f"{BASE}/interviews/{iid}/draft", json={"text": "Shared document"}, headers=auth(leaver))
    file(client, leaver, iid)
    events.publish(db, "user.deleted", {"user_id": leaver.id})
    db.commit()
    row = db.get(HandoverInterview, iid)
    db.refresh(row)
    assert (row.leaver_id, row.turns, row.draft) == ("", [], None)
    doc = documents(client, admin, gid).json()[0]
    assert doc["document"] == "Shared document" and doc["author"] == "A former member" and doc["leaver_id"] is None


def test_no_interview_for_a_closed_account(db, make_user):
    from agora.modules.handover import api

    _, leaver, gid = lab(db, make_user)
    leaver.status = "deleted"
    db.commit()
    assert api.start_exit_interview(db, gid, leaver.id) is None
