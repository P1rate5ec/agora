"""Vote integrity, edits, branches, rewrites, evidence, moderation, privacy, archiving, export and erasure."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core import events, groups
from agora.core.ids import utcnow
from agora.modules.tickles import api as t_api
from agora.modules.tickles.models import TickleProposal, TickleRevision, TickleVote
from tests.conftest import auth
from tests.tickles.test_tickles import mk, propose, vote, world  # noqa: F401


def get(client, tid, user):
    return client.get(f"/v1/tickles/{tid}", headers=auth(user)).json()


def accept(client, tid, author, voters, text, **extra):
    p = propose(client, tid, author, text, **extra)
    for v in voters:
        r = vote(client, p["id"], v)
    assert r.json()["status"] == "accepted", r.text
    return r.json()


def test_no_is_not_outvoted_by_an_equal_yes(client, world):  # noqa: F811
    g, (a, b, c, d), _ = world
    tid = mk(client, g, a)
    p = propose(client, tid, a)
    vote(client, p["id"], a, "no")
    vote(client, p["id"], b, "no")
    vote(client, p["id"], c)
    assert vote(client, p["id"], d).json()["status"] == "open"  # 2 to 2: the threshold alone does not carry a tie
    assert vote(client, p["id"], a, "clear").json()["status"] == "accepted"


def test_closed_counts_are_a_snapshot_and_leaving_recounts(client, db, world, make_user):  # noqa: F811
    g, (a, b, c, d), _ = world
    for i in range(2):
        groups.add_member(db, g.id, make_user(f"X{i}").id)
    db.commit()
    tid = mk(client, g, a)  # 6 members: 3 yes needed
    p, q = propose(client, tid, a, "Snapshot."), propose(client, tid, b, "Carried by leaving.")
    for v in (a, b, c):
        vote(client, p["id"], v)
    vote(client, q["id"], a)
    vote(client, q["id"], b)
    for u in (c, d):  # 4 members: 2 yes are now enough, with nobody voting again
        groups.remove_member(db, g.id, u.id)
    db.commit()
    rows = {x["id"]: x for x in client.get(f"/v1/tickles/{tid}/proposals", headers=auth(a)).json()["items"]}
    assert rows[q["id"]]["status"] == "accepted"
    assert (rows[p["id"]]["yes"], rows[p["id"]]["threshold"], rows[p["id"]]["member_count"]) == (3, 3, 6)


def test_edit_clears_votes_and_withdraw_closes(client, world):  # noqa: F811
    g, (a, b, *_), stranger = world
    tid = mk(client, g, a, "public")
    p = propose(client, tid, stranger, "First words.")
    vote(client, p["id"], a)
    url = f"/v1/tickles/proposals/{p['id']}"
    assert client.put(url, json={"text": "Mine now"}, headers=auth(b)).status_code == 403
    r = client.put(url, json={"text": "Other words."}, headers=auth(stranger)).json()
    assert (r["text"], r["yes"]) == ("Other words.", 0) and r["edited_at"]
    assert client.post(f"{url}/withdraw", headers=auth(b)).status_code == 403
    assert client.post(f"{url}/withdraw", headers=auth(stranger)).json()["status"] == "withdrawn"
    assert vote(client, p["id"], b).status_code == 409
    assert client.put(url, json={"text": "late"}, headers=auth(stranger)).status_code == 409


def test_duplicate_and_too_many_open_proposals(client, world):  # noqa: F811
    g, (a, *_), _ = world
    tid = mk(client, g, a)
    for i in range(10):
        propose(client, tid, a, f"Idea {i}")
    url = f"/v1/tickles/{tid}/proposals"
    assert client.post(url, json={"text": "Idea 0"}, headers=auth(a)).status_code == 409
    assert client.post(url, json={"text": "Idea 11"}, headers=auth(a)).status_code == 409
    page = client.get(f"{url}?limit=4&offset=8", headers=auth(a)).json()
    assert len(page["items"]) == 2 and page["next_offset"] is None


def test_branches_and_rewrites_are_voted(client, db, world):  # noqa: F811
    g, (a, b, c, d), _ = world
    tid = mk(client, g, a)
    root = accept(client, tid, a, (a, b), "The sea rose.")["canon_id"]
    accept(client, tid, a, (a, b), "Cities moved inland.")
    accept(client, tid, c, (a, b), "Or cities floated.", parent_canon_id=root, branch_name="Floating")
    body = get(client, tid, a)
    branch = body["branches"][0]
    assert branch["name"] == "Floating" and branch["from_canon_id"] == root
    accept(client, tid, d, (a, b), "Rafts had gardens.", branch_id=branch["id"])
    accept(client, tid, d, (a, b), "A second fork.", parent_canon_id=root, branch_name="Floating")
    body = get(client, tid, a)
    assert [x["name"] for x in body["branches"]] == ["Floating", "Floating (2)"]
    assert [e["branch_id"] for e in body["canon"]].count(branch["id"]) == 2
    first = propose(client, tid, b, "The sea rose two metres.", replaces_canon_id=root)
    stale = propose(client, tid, c, "The sea boiled.", replaces_canon_id=root)
    for v in (a, b):
        vote(client, first["id"], v)
    entry = get(client, tid, a)["canon"][0]
    assert entry["text"] == "The sea rose two metres." and entry["revision"] == 2
    assert [h["text"] for h in entry["history"]] == ["The sea rose."]
    vote(client, stale["id"], a)
    r = vote(client, stale["id"], b).json()
    assert (r["status"], r["close_reason"]) == ("rejected", "superseded")
    url = f"/v1/tickles/{tid}/proposals"
    bad = {"text": "x", "parent_canon_id": root, "branch_id": branch["id"]}
    assert client.post(url, json=bad, headers=auth(a)).status_code == 400
    assert client.post(url, json={"text": "x", "branch_id": "nope"}, headers=auth(a)).status_code == 400


def test_evidence_is_human_cited_and_safe(client, db, world, make_user):  # noqa: F811
    g, (a, b, *_), stranger = world
    bot = make_user("Bot", is_agent=True, owner_user_id=a.id)
    groups.add_member(db, g.id, bot.id)
    db.commit()
    tid = mk(client, g, a, "public", kind="scifi_real")
    url = f"/v1/tickles/{tid}/evidence"
    item = {"url": "https://example.org/paper", "title": "A lab did it", "direction": "toward"}
    for bad in ("javascript:alert(1)", "data:text/html,x", "https://u:p@example.org/", "not a link at all"):
        assert client.post(url, json={**item, "url": bad}, headers=auth(a)).status_code == 400
    assert client.post(url, json=item, headers=auth(bot)).status_code == 403
    assert client.post(url, json=item, headers=auth(stranger)).status_code == 403
    eid = client.post(url, json=item, headers=auth(a)).json()["items"][0]["id"]
    assert client.post(url, json=item, headers=auth(b)).status_code == 409
    weigh = f"/v1/tickles/evidence/{eid}/verdict"
    assert client.post(weigh, json={"verdict": "holds"}, headers=auth(a)).status_code == 403
    client.post(weigh, json={"verdict": "holds"}, headers=auth(b))
    got = client.post(weigh, json={"verdict": "weak"}, headers=auth(b)).json()["items"][0]
    assert (got["holds"], got["weak"], got["my_verdict"]) == (0, 1, "weak")
    assert get(client, tid, stranger)["evidence"][0]["url"] == item["url"]
    assert client.delete(f"/v1/tickles/evidence/{eid}", headers=auth(b)).status_code == 403
    assert client.delete(f"/v1/tickles/evidence/{eid}", headers=auth(a)).status_code == 204


def test_agents_need_a_group_that_lets_them_post(client, db, make_user):
    a, bot = make_user("Ann"), make_user("Bot", is_agent=True)
    g = groups.create_group(db, "Readers", a.id, [bot.id], ai_policy="read")
    db.commit()
    tid = mk(client, g, a, "public")
    r = client.post(f"/v1/tickles/{tid}/proposals", json={"text": "beep"}, headers=auth(bot))
    assert r.status_code == 403
    r = client.post("/v1/tickles", json={"group_id": g.id, "title": "Bot topic", "visibility": "private"}, headers=auth(bot))
    assert r.status_code == 403
    g.ai_policy = "humans_only"
    db.commit()
    private = mk(client, g, a)
    assert client.get(f"/v1/tickles/{private}", headers=auth(bot)).status_code == 404


def test_removed_members_cannot_add_to_public_tickles(client, world, monkeypatch):  # noqa: F811
    g, (a, *_), stranger = world
    tid = mk(client, g, a, "public")
    from agora.modules.groups import api as groups_api

    monkeypatch.setattr(groups_api, "membership_state", lambda db, gid, uid: "banned")
    assert client.post(f"/v1/tickles/{tid}/proposals", json={"text": "hi"}, headers=auth(stranger)).status_code == 403


def test_blocked_authors_are_hidden_from_the_viewer(client, world, monkeypatch):  # noqa: F811
    g, (a, b, c, _), _ = world
    tid = mk(client, g, a)
    accept(client, tid, b, (a, c), "Written by Ben.")
    open_one = propose(client, tid, b, "Also Ben.")
    from agora.modules.moderation import api as mod

    monkeypatch.setattr(mod, "is_blocked", lambda db, x, y: {x, y} == {a.id, b.id})
    monkeypatch.setattr(mod, "blocked_ids", lambda db, u: {a.id: {b.id}, b.id: {a.id}}.get(u, set()))
    entry = get(client, tid, a)["canon"][0]
    assert entry["hidden"] and entry["text"] == "" and entry["author_id"] is None
    assert client.get(f"/v1/tickles/{tid}/proposals?status=open", headers=auth(a)).json()["items"] == []
    assert vote(client, open_one["id"], a).status_code == 404


def test_report_and_removal(client, db, world, make_user):  # noqa: F811
    g, (a, b, c, _), stranger = world
    tid = mk(client, g, a)
    done = accept(client, tid, b, (a, c), "A rude entry.")
    open_one = propose(client, tid, b, "A rude proposal.")
    report = {"target": "canon", "target_id": done["canon_id"], "reason": "harassment"}
    assert client.post("/v1/tickles/report", json=report, headers=auth(stranger)).status_code == 404
    assert client.post("/v1/tickles/report", json=report, headers=auth(c)).status_code == 201
    from agora.modules.moderation.models import Report

    assert "A rude entry." in db.execute(select(Report.details)).scalar_one()
    remove = {"target": "canon", "target_id": done["canon_id"]}
    assert client.post("/v1/tickles/remove", json=remove, headers=auth(c)).status_code == 403
    assert client.post("/v1/tickles/remove", json=remove, headers=auth(stranger)).status_code == 404
    assert client.post("/v1/tickles/remove", json=remove, headers=auth(a)).status_code == 204
    entry = get(client, tid, c)["canon"][0]
    assert entry["removed"] and entry["text"] == "" and entry["history"] == []
    in_canon = {"target": "proposal", "target_id": done["id"]}
    assert client.post("/v1/tickles/remove", json=in_canon, headers=auth(a)).status_code == 400
    staff = make_user("Mod")
    gone = {"target": "proposal", "target_id": open_one["id"]}
    assert client.post("/v1/tickles/moderation/remove", json=gone, headers=auth(staff)).status_code == 403
    r = client.post("/v1/tickles/moderation/remove", json=gone, headers=auth(staff, "moderator"))
    assert r.status_code == 204 and vote(client, open_one["id"], a).status_code == 404


def test_archive_edit_delete_and_visibility(client, world):  # noqa: F811
    g, (a, b, *_), stranger = world
    tid = mk(client, g, a)
    url = f"/v1/tickles/{tid}"
    assert client.patch(url, json={"title": "Nope"}, headers=auth(b)).status_code == 403
    assert client.patch(url, json={"title": "Nope"}, headers=auth(stranger)).status_code == 404
    assert client.patch(url, json={"title": "Renamed", "visibility": "public"}, headers=auth(a)).json()["title"] == "Renamed"
    assert client.patch(url, json={"visibility": "private"}, headers=auth(a)).status_code == 200
    p = propose(client, tid, b)
    assert client.patch(url, json={"visibility": "public"}, headers=auth(a)).status_code == 409  # B wrote in private
    assert client.delete(url, headers=auth(a)).status_code == 409
    assert client.patch(url, json={"archived": True}, headers=auth(a)).json()["status"] == "archived"
    assert vote(client, p["id"], a).status_code == 409
    assert client.post(f"{url}/proposals", json={"text": "late"}, headers=auth(a)).status_code == 409
    assert client.patch(url, json={"archived": False}, headers=auth(a)).status_code == 200
    empty = mk(client, g, a)
    assert client.delete(f"/v1/tickles/{empty}", headers=auth(a)).status_code == 204
    assert client.get(f"/v1/tickles/{empty}", headers=auth(a)).status_code == 404


def test_archived_group_is_read_only(client, db, world):  # noqa: F811
    g, (a, *_), _ = world
    tid = mk(client, g, a)
    p = propose(client, tid, a)
    g.status = "archived"
    db.commit()
    assert get(client, tid, a)["archived"] is True
    assert vote(client, p["id"], a).status_code == 409


def test_export_and_erasure(client, db, world):  # noqa: F811
    g, (a, b, *_), _ = world
    tid = mk(client, g, a, kind="scifi_real")
    accept(client, tid, b, (a, b), "Kept in the canon.")
    mine = propose(client, tid, b, "Still open.")
    vote(client, mine["id"], b)
    client.post(f"/v1/tickles/{tid}/reality", json={"score": 3}, headers=auth(b))
    client.post(f"/v1/tickles/{tid}/evidence", headers=auth(b),
                json={"url": "https://example.org/x", "title": "A link", "direction": "against"})
    out = t_api.export_user_data(db, b.id)
    for key in ("proposals", "canon_entries", "votes", "reality_ratings", "evidence"):
        assert out[key], key
    events.publish(db, "user.deleted", {"user_id": b.id})
    db.commit()
    assert not any(v for k, v in t_api.export_user_data(db, b.id).items())
    body = get(client, tid, a)
    assert body["canon"][0]["text"] == "Kept in the canon." and body["canon"][0]["author_id"] == "deleted"
    assert body["evidence"] == [] and body["reality_meter"]["count"] == 0
    row = db.get(TickleProposal, mine["id"])
    db.refresh(row)
    assert (row.status, row.text, row.proposer_id) == ("withdrawn", "", "deleted")
    assert db.execute(select(TickleVote).where(TickleVote.user_id == b.id)).first() is None
    assert db.execute(select(TickleRevision.author_id)).scalars().all() == ["deleted"]


def test_expiry_job_and_notifications(client, db, world):  # noqa: F811
    g, (a, b, *_), _ = world
    tid = mk(client, g, a)
    p = propose(client, tid, b)
    db.get(TickleProposal, p["id"]).created_at = utcnow() - timedelta(days=20)
    db.commit()
    assert t_api.expire_due(db) == 1
    db.commit()
    from agora.core.models import EventLog

    kinds = [e.payload["kind"] for e in db.execute(select(EventLog).where(EventLog.type == "notify")).scalars()]
    assert kinds.count("tickles.proposal_rejected") == 1


@pytest.mark.parametrize("method,path", [("get", ""), ("patch", ""), ("delete", ""), ("get", "/proposals"),
                                         ("post", "/reality"), ("post", "/evidence")])
def test_private_tickle_is_404_on_every_route(client, world, method, path):  # noqa: F811
    g, (a, *_), stranger = world
    tid = mk(client, g, a)
    body = {"score": 1} if path == "/reality" else {"url": "https://example.org", "title": "abc", "direction": "toward"}
    kwargs = {"json": body} if method in ("post", "patch") else {}
    r = client.request(method, f"/v1/tickles/{tid}{path}", headers=auth(stranger), **kwargs)
    assert r.status_code == 404
