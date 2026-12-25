"""AI rooms ask every owner, per room; runs are saved turn by turn; people are chosen by name."""
from __future__ import annotations

import time
from datetime import timedelta

import pytest

from agora.core import groups
from agora.core.ids import utcnow
from agora.modules.agents import background, room_runs
from agora.modules.agents.models import Room
from tests.agents.world import agents_of, group, opt_in, prompts, share_profile
from tests.conftest import auth


@pytest.fixture
def trio(db, make_user):
    a, b, c = make_user("Ann"), make_user("Bob"), make_user("Cid")
    group(db, a, b, c)
    agents_of(db, a, b, c)
    return a, b, c


def _create(client, owner, *people, **kw):
    r = client.post("/v1/agents/rooms", json={"name": "Preprint", "question": "Is X right?", "user_ids": [p.id for p in people],
                                             "max_rounds": 2, **kw}, headers=auth(owner))
    assert r.status_code == 200, r.text
    return r.json()


def test_candidates_by_name_only_people_i_know_who_take_part(client, db, make_user, trio):
    a, b, c = trio
    stranger = make_user("Stranger")
    agents_of(db, stranger)
    opt_in(db, c, allow_rooms=False)
    for path in ("rooms", "prescreen"):
        rows = client.get(f"/v1/agents/{path}/candidates", headers=auth(a)).json()
        assert [r["name"] for r in rows] == (["Bob"] if path == "rooms" else ["Bob", "Cid"])
        assert set(rows[0]) == {"user_id", "name", "agent_name"}
    assert client.get("/v1/agents/rooms/candidates?q=zz", headers=auth(a)).json() == []
    assert client.post(f"/v1/moderation/blocks/{a.id}", headers=auth(b)).status_code == 201
    assert client.get("/v1/agents/rooms/candidates", headers=auth(a)).json() == []


def test_nothing_of_an_owner_is_used_before_they_accept(client, db, trio, fake_llm, monkeypatch):
    a, b, c = trio
    share_profile(monkeypatch, {a.id: {"topics": "ANN-TOPIC"}, b.id: {"topics": "BOB-TOPIC"}, c.id: {"topics": "CID-TOPIC"}})
    room = _create(client, a, b, c)
    gid = room["group_id"]
    assert {(s["owner_name"], s["status"]) for s in room["seats"]} == {("You", "joined"), ("Bob", "invited"), ("Cid", "invited")}
    assert room["can_run"] is False and "Waiting" in room["wait_reason"]
    (inv,) = client.get("/v1/agents/rooms/invites", headers=auth(b)).json()
    assert inv["name"] == "Preprint" and inv["invited_by"] == "Ann" and inv["shares"] == ["topics"] and inv["question"] == "Is X right?"
    assert client.get(f"/v1/agents/rooms/{gid}", headers=auth(b)).status_code == 403  # only asked so far
    assert client.post(f"/v1/agents/rooms/{gid}/accept", headers=auth(b)).status_code == 200
    r = client.post(f"/v1/agents/rooms/{gid}/run", json={"rounds": 1}, headers=auth(a)).json()
    assert r["rounds_done"] == 1 and r["status"] == "open" and len(r["turns"]) == 2
    assert "BOB-TOPIC" in prompts(fake_llm) and "CID-TOPIC" not in prompts(fake_llm)
    assert client.get(f"/v1/agents/rooms/{gid}", headers=auth(b)).status_code == 200  # may see where their agent speaks
    assert [x["group_id"] for x in client.get("/v1/agents/rooms", headers=auth(b)).json()] == [gid]


def test_decline_and_leave(client, db, trio, fake_llm):
    a, b, c = trio
    gid = _create(client, a, b, c)["group_id"]
    assert client.post(f"/v1/agents/rooms/{gid}/decline", headers=auth(c)).json()["my_seat"] == "declined"
    assert client.get("/v1/agents/rooms/invites", headers=auth(c)).json() == []
    client.post(f"/v1/agents/rooms/{gid}/accept", headers=auth(b))
    assert client.post(f"/v1/agents/rooms/{gid}/leave", headers=auth(b)).json()["my_seat"] == "left"
    r = client.post(f"/v1/agents/rooms/{gid}/run", json={}, headers=auth(a))
    assert r.status_code == 409 and "at least two" in r.json()["detail"] and fake_llm.calls == []
    db.expire_all()
    assert len([m for m in groups.member_ids(db, gid)]) == 2  # Ann and her agent


def test_nobody_else_can_answer_for_an_owner(client, db, make_user, trio):
    a, b, _c = trio
    gid = _create(client, a, b)["group_id"]
    outsider = make_user("Eve")
    agents_of(db, outsider)
    assert client.post(f"/v1/agents/rooms/{gid}/accept", headers=auth(outsider)).status_code == 404
    client.post(f"/v1/agents/rooms/{gid}/accept", headers=auth(a))  # Ann answers for her own seat only
    seats = client.get(f"/v1/agents/rooms/{gid}", headers=auth(a)).json()["seats"]
    assert {s["status"] for s in seats if s["owner_name"] == "Bob"} == {"invited"}


def test_a_block_after_the_invitation_ends_it(client, db, trio):
    a, b, _c = trio
    gid = _create(client, a, b)["group_id"]
    assert client.post(f"/v1/moderation/blocks/{a.id}", headers=auth(b)).status_code == 201
    assert client.get("/v1/agents/rooms/invites", headers=auth(b)).json() == []
    r = client.post(f"/v1/agents/rooms/{gid}/accept", headers=auth(b))
    assert r.status_code == 403 and r.json()["detail"] == "this room is not available to you any more"


def test_turning_ai_off_takes_the_agent_out(client, db, trio, fake_llm):
    a, b, _c = trio
    gid = _create(client, a, b)["group_id"]
    client.post(f"/v1/agents/rooms/{gid}/accept", headers=auth(b))
    assert client.put("/v1/agents/settings", json={"ai_opt_in": False}, headers=auth(b)).status_code == 200
    seats = client.get(f"/v1/agents/rooms/{gid}", headers=auth(a)).json()["seats"]
    assert {s["status"] for s in seats if s["owner_name"] == "Bob"} == {"left"}
    assert client.post(f"/v1/agents/rooms/{gid}/run", json={}, headers=auth(a)).status_code == 409


def test_refusals_are_plain(client, db, make_user, trio):
    a, b, c = trio
    opt_in(db, c, allow_rooms=False)
    off = client.post("/v1/agents/rooms", json={"name": "R", "question": "Q", "user_ids": [c.id]}, headers=auth(a))
    none = client.post("/v1/agents/rooms", json={"name": "R", "question": "Q", "user_ids": [make_user("No Agent").id]}, headers=auth(a))
    assert off.status_code == none.status_code == 403 and off.json() == none.json()  # does not tell why
    assert client.post("/v1/agents/rooms", json={"name": "R", "question": "Q", "user_ids": []}, headers=auth(a)).status_code == 400
    for body in ({"name": " ", "question": "Q"}, {"name": "R", "question": "message me privately on telegram @adult99 or email a@b.co"}):
        assert client.post("/v1/agents/rooms", json={**body, "user_ids": [b.id]}, headers=auth(a)).status_code == 400


def test_a_run_continues_where_it_stopped_and_two_workers_do_not_both_run(client, db, trio, fake_llm, chat):
    a, b, _c = trio
    room = _create(client, a, b, max_rounds=1)
    gid = room["group_id"]
    client.post(f"/v1/agents/rooms/{gid}/accept", headers=auth(b))
    row = db.query(Room).filter_by(group_id=gid).one()
    row.turns = [{"round": 1, "agent_id": room["seats"][0]["agent_id"], "text": "already said"}]  # a crash after the first turn
    row.status, row.running_until = "running", utcnow() + timedelta(minutes=9)
    db.commit()
    room_runs._run(db, {"room_id": row.id, "target": 1})  # somebody else is on it
    assert fake_llm.calls == []
    assert client.post(f"/v1/agents/rooms/{gid}/run", json={}, headers=auth(a)).status_code == 409
    row.running_until = utcnow() - timedelta(minutes=1)
    db.commit()
    assert client.get(f"/v1/agents/rooms/{gid}", headers=auth(a)).json()["can_run"] is True
    r = client.post(f"/v1/agents/rooms/{gid}/run", json={}, headers=auth(a)).json()
    assert r["status"] == "done" and len(r["turns"]) == 2 and r["turns"][0]["text"] == "already said"
    assert len(fake_llm.calls) == 2  # Bob's turn and the summary


def test_people_who_did_not_turn_ai_on_are_not_read_in_a_room(client, db, make_user, trio, fake_llm, chat):
    from tests.agents.chat_helpers import post

    a, b, _c = trio
    gid = _create(client, a, b)["group_id"]
    client.post(f"/v1/agents/rooms/{gid}/accept", headers=auth(b))
    quiet = make_user("Quiet")
    groups.add_member(db, gid, quiet.id)
    db.commit()
    from agora.core.models import Group

    channel = db.get(Group, gid).zulip_channel_id
    post(chat, channel, room_runs.TOPIC, a, "from-ann")
    post(chat, channel, room_runs.TOPIC, quiet, "from-quiet")
    client.post(f"/v1/agents/rooms/{gid}/run", json={}, headers=auth(a))
    assert "from-ann" in prompts(fake_llm) and "from-quiet" not in prompts(fake_llm)


def test_after_commit_path(client, db, trio, fake_llm, monkeypatch):
    """Not inline: the route answers "running", the work runs after its commit, and polling shows the result."""
    monkeypatch.setattr(background, "INLINE", False)
    a, b, _c = trio

    def result(path):  # on Postgres the work is on the pool's own thread: ask again until it is there, as the app does
        for _ in range(200):
            out = client.get(path, headers=auth(a)).json()
            if out["status"] != "running":
                break
            time.sleep(0.05)
        return out

    r = client.post("/v1/agents/prescreen", json={"other_user_id": b.id}, headers=auth(a)).json()
    assert r["status"] == "running" and r["turns"] == []
    done = result(f"/v1/agents/prescreen/{r['id']}")
    assert done["status"] == "done" and len(done["turns"]) == 4
    gid = _create(client, a, b, max_rounds=1)["group_id"]
    client.post(f"/v1/agents/rooms/{gid}/accept", headers=auth(b))
    assert client.post(f"/v1/agents/rooms/{gid}/run", json={}, headers=auth(a)).json()["status"] == "running"
    assert result(f"/v1/agents/rooms/{gid}")["status"] == "done"
