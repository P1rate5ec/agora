"""Asking and the tally: who is asked, when numbers appear, how a question ends."""
import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from agora.core import groups as cg
from agora.core.embeddings import HashingEmbedder, set_embedder
from agora.core.models import EventLog, User
from agora.modules.moderation.models import Block
from agora.modules.tally import releases, routing
from agora.modules.tally.models import TallyAnswer, TallyDelivery, TallyQuestion, TallyResponder
from tests.conftest import auth

from .helpers import COUNT, FAILED, Q, ask, inbox, respond, tick, view, world


def test_ask_answer_and_daily_tally(client, db, make_user):
    asker, members, gids = world(db, make_user)
    qid = ask(client, db, asker, tags=["western blot"])
    assert view(client, asker, qid)["state"] == "waiting"
    items = inbox(client, members[0], gids[0])
    assert len(items) == 1 and "asker" not in str(items[0]).lower() and asker.id not in str(items[0])
    assert len(items[0]["received_on"]) == 10  # a date, not a time
    assert client.get(f"/v1/tally/groups/{gids[0]}/inbox", headers=auth(asker)).status_code == 403

    respond(client, members[0], gids[0], **FAILED, note="antibody lot mattered")
    respond(client, members[1], gids[1], **FAILED)
    tick(db, 3)
    v = view(client, asker, qid)
    assert v["released"] is False and "notes" not in v and "responded" not in v
    respond(client, members[2], gids[2], **COUNT)
    respond(client, members[3], gids[3], choice="silent")
    assert view(client, asker, qid)["released"] is False  # never at the moment the K-th group answers
    tick(db, 5)
    v = view(client, asker, qid)
    assert v["released"] is True and v["state"] == "released"
    assert v["responded"] == 3 and v["tried"] == 2 and v["just_counted"] == 1
    assert v["outcomes"]["could_not_reproduce"] == 2 and v["notes"] == ["antibody lot mattered"]
    assert v["summary"] == "2 tried, 2 couldn't reproduce it"
    assert not [g for g in gids if g in str(v)]
    assert client.get(f"/v1/tally/questions/{qid}", headers=auth(members[0])).status_code == 404


def test_a_shown_tally_waits_for_k_more_groups(client, db, make_user):
    asker, members, gids = world(db, make_user, n=6)
    qid = ask(client, db, asker)
    for i in range(3):
        respond(client, members[i], gids[i], **COUNT)
    tick(db, 2)
    first = view(client, asker, qid)
    for i in (3, 4):
        respond(client, members[i], gids[i], **FAILED, note=f"note {i}")
    tick(db, 5)
    assert view(client, asker, qid) == first  # two new answers: nothing at all changes
    respond(client, members[5], gids[5], **FAILED)
    assert view(client, asker, qid) == first
    tick(db, 7)
    v = view(client, asker, qid)
    assert v["responded"] == 6 and v["notes"] == ["note 3", "note 4"]


def test_nothing_changes_within_a_day(client, db, make_user):
    asker, members, gids = world(db, make_user, n=6)
    qid = ask(client, db, asker)
    for i in range(3):
        respond(client, members[i], gids[i], **COUNT)
    q = db.get(TallyQuestion, qid)
    db.refresh(q)
    look = q.next_look_at.replace(tzinfo=UTC)
    assert (look.hour, look.minute, look.second) == (0, 0, 0)
    assert look >= q.created_at.replace(tzinfo=UTC) + timedelta(hours=12)
    releases.tick(db, look - timedelta(seconds=1))
    assert q.shown is None
    releases.tick(db, look)
    assert q.shown["responded"] == 3
    db.commit()
    for i in range(3, 6):
        respond(client, members[i], gids[i], **COUNT)
    db.expire_all()
    releases.tick(db, look + timedelta(hours=23))
    assert q.shown["responded"] == 3
    releases.tick(db, look + timedelta(hours=24))
    assert q.shown["responded"] == 6


def test_asking_says_nothing_about_who_was_asked(client, db, make_user):
    """Same answer, same words and no extra field whether nobody or four groups matched."""
    asker, _, _ = world(db, make_user)
    a = ask(client, db, asker)
    b = ask(client, db, asker, text="Has anyone tried knitting underwater baskets upside down?")
    va, vb = view(client, asker, a), view(client, asker, b)
    same = set(va) - {"id", "text", "created_at"}
    assert set(va) == set(vb) and {k: va[k] for k in same} == {k: vb[k] for k in same}
    assert "groups_asked" not in va


def test_own_blocked_new_closed_and_opted_out_groups_are_not_asked(client, db, make_user):
    asker, members, gids = world(db, make_user, n=8)
    cg.add_member(db, gids[0], asker.id)
    cg.add_member(db, gids[1], asker.id)
    cg.remove_member(db, gids[1], asker.id)  # was in it once
    second = make_user("Second")
    cg.add_member(db, gids[2], second.id)
    db.add(Block(blocker_id=second.id, blocked_id=asker.id))  # any member, not only an admin
    from agora.core.models import Group

    db.get(Group, gids[3]).created_at = datetime.now(UTC)  # made just now, perhaps for this question
    db.get(Group, gids[4]).status = "archived"
    db.get(Group, gids[5]).kind = "interview"
    db.commit()
    assert client.put(f"/v1/tally/groups/{gids[6]}/settings", json={"opted_out": True}, headers=auth(members[6])).status_code == 200
    qid = ask(client, db, asker)
    asked = set(db.scalars(select(TallyDelivery.group_id).where(TallyDelivery.question_id == qid)))
    assert asked == {gids[7]}


def test_younger_and_adult_members_are_not_mixed(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    asker, _members, gids = world(db, make_user, n=2)
    young = make_user("Young", adult_confirmed=False, age_checked=True)
    cg.add_member(db, gids[0], young.id)
    db.commit()
    qid = ask(client, db, asker)
    assert set(db.scalars(select(TallyDelivery.group_id).where(TallyDelivery.question_id == qid))) == {gids[1]}


def test_routing_never_embeds_groups_and_stays_bounded(client, db, make_user, monkeypatch):
    asker, _members, gids = world(db, make_user, n=6)
    tick(db)

    class Counting(HashingEmbedder):
        texts = 0

        def embed(self, texts):
            Counting.texts += len(texts)
            return super().embed(texts)

    set_embedder(Counting(256))
    monkeypatch.setattr(routing.rules, "MAX_GROUPS", 4)
    qid = ask(client, db, asker)
    assert Counting.texts == 1  # the question itself
    assert len(db.scalars(select(TallyDelivery).where(TallyDelivery.question_id == qid)).all()) == 4
    # A changed description is picked up by the next run, alone.
    from agora.core.models import Group

    db.get(Group, gids[0]).description = "now about something else"
    db.get(Group, gids[0]).updated_at = datetime.now(UTC) + timedelta(seconds=1)
    db.commit()
    tick(db)
    assert Counting.texts == 2


def test_questions_wait_until_every_group_is_indexed(client, db, make_user, monkeypatch):
    asker, _, _ = world(db, make_user, n=4)
    monkeypatch.setattr(routing, "INDEX_BATCH", 3)
    monkeypatch.setattr(routing.reindex_stale, "__defaults__", (3,))
    qid = ask(client, db, asker)
    assert db.get(TallyQuestion, qid, populate_existing=True).routed_at is None
    tick(db)
    assert db.get(TallyQuestion, qid, populate_existing=True).routed_at is not None
    assert len(db.scalars(select(TallyDelivery)).all()) == 4


def test_topics_only_matching_and_full_inbox(client, db, make_user, monkeypatch):
    asker, members, gids = world(db, make_user, n=2)
    h = auth(members[0])
    out = client.put(f"/v1/tally/groups/{gids[0]}/settings", json={"topics": ["glaciers"], "topics_only": True}, headers=h).json()
    assert out["topics_only"] is True and out["can_edit"] is True
    ask(client, db, asker)
    assert inbox(client, members[0], gids[0]) == [] and len(inbox(client, members[1], gids[1])) == 1
    monkeypatch.setattr(routing.rules, "MAX_WAITING", 1)
    ask(client, db, asker, text=Q + " Second one.")
    assert len(inbox(client, members[1], gids[1])) == 1


def test_only_admins_are_told_and_at_most_once_a_day(client, db, make_user):
    asker, members, gids = world(db, make_user, n=2)
    plain = make_user("Plain")
    cg.add_member(db, gids[0], plain.id)
    cg.add_member(db, gids[1], members[0].id, role="admin")
    db.commit()
    for i in range(3):
        ask(client, db, asker, text=f"{Q} Variant {i}.")
    told = [e.payload["user_id"] for e in db.scalars(select(EventLog).where(EventLog.type == "notify"))
            if e.payload["kind"] == "tally.question"]
    assert sorted(told) == sorted([members[0].id, members[1].id])


def test_limits_double_submit_and_k(client, db, make_user):
    asker, _, _ = world(db, make_user, n=1)
    h = auth(asker)
    assert client.post("/v1/tally/questions", json={"text": Q, "k": 1}, headers=h).status_code == 400
    assert client.post("/v1/tally/questions", json={"text": Q}, headers=h).status_code == 200
    assert client.post("/v1/tally/questions", json={"text": Q}, headers=h).status_code == 409
    for i in range(4):
        r = client.post("/v1/tally/questions", json={"text": f"{Q} {i}"}, headers=h)
        assert r.status_code == 200
    assert client.post("/v1/tally/questions", json={"text": f"{Q} 9"}, headers=h).status_code == 429
    # Withdrawing does not give the day's questions back.
    assert client.delete(f"/v1/tally/questions/{r.json()['id']}", headers=h).status_code == 200
    assert client.post("/v1/tally/questions", json={"text": f"{Q} 9"}, headers=h).status_code == 429
    page = client.get("/v1/tally/questions?limit=2&offset=1", headers=h).json()
    assert [p["text"] for p in page] == [f"{Q} 1", f"{Q} 0"]


def test_naming_a_paper_or_person_needs_a_second_look(client, db, make_user):
    asker, _, _ = world(db, make_user, n=1)
    h = auth(asker)
    codes = lambda t: [w["code"] for w in client.post(
        "/v1/tally/questions/check-wording", json={"text": t}, headers=h).json()["warnings"]]
    assert codes("Did the antibody protocol from Quillfeather 2024 work for you?") == ["paper"]
    assert codes("Did Quillfeather et al. work for you?") == ["paper"]
    assert codes("see 10.1234/abc.def please") == ["paper"]
    assert codes("Anyone reproduce Quillfeather's protocol?") == ["person"]
    assert codes("Is Dr. Quillfeather right about this?") == ["person"]
    assert codes("look at https://example.org/x") == ["link"]
    for fine in (Q, "In 2024 did anyone try CRISPR in kelp?", "Since March 2023 our Western blots fail", "Student's t test on small samples?"):
        assert codes(fine) == [], fine
    named = "Did the antibody protocol from Quillfeather 2024 work for you?"
    r = client.post("/v1/tally/questions", json={"text": named}, headers=h)
    assert r.status_code == 409 and "name a paper" in r.json()["detail"]
    assert client.post("/v1/tally/questions", json={"text": named, "wording_ok": True}, headers=h).status_code == 200


def test_close_shows_the_last_tally_only_at_the_next_daily_look(client, db, make_user):
    asker, members, gids = world(db, make_user, n=5)
    qid = ask(client, db, asker)
    for i in range(3):
        respond(client, members[i], gids[i], **COUNT)
    waiting = inbox(client, members[3], gids[3])[0]["id"]
    assert client.post(f"/v1/tally/questions/{qid}/close", headers=auth(members[0])).status_code == 404
    v = client.post(f"/v1/tally/questions/{qid}/close", headers=auth(asker)).json()
    assert v["state"] == "closing" and v["released"] is False
    assert client.post(f"/v1/tally/questions/{qid}/close", headers=auth(asker)).status_code == 409
    assert client.post(f"/v1/tally/inbox/{waiting}/respond", json=COUNT, headers=auth(members[3])).status_code == 404
    assert db.scalars(select(TallyResponder)).all() == []
    tick(db, 1)
    v = view(client, asker, qid)
    assert v["state"] == "closed" and v["responded"] == 3
    assert db.scalars(select(TallyAnswer)).all() == []  # only the snapshot is kept
    decided = inbox(client, members[0], gids[0])[0]
    assert decided["open"] is False and decided["can_decide"] is False
    tick(db, 40)
    assert inbox(client, members[0], gids[0]) == []
    assert view(client, asker, qid)["responded"] == 3


def test_a_question_ends_by_itself_and_leftover_answers_are_never_shown(client, db, make_user):
    asker, members, gids = world(db, make_user, n=2)
    qid = ask(client, db, asker)
    respond(client, members[0], gids[0], **FAILED, note="only one")
    tick(db, 29)
    assert view(client, asker, qid)["state"] == "waiting"
    tick(db, 32)
    v = view(client, asker, qid)
    assert v["state"] == "no_tally" and v["status"] == "closed" and "only one" not in json.dumps(v)
    assert db.scalars(select(TallyAnswer)).all() == []
    kinds = [e.payload["kind"] for e in db.scalars(select(EventLog).where(EventLog.type == "notify"))]
    assert kinds.count("tally.ended") == 1


def test_withdraw_and_replace(client, db, make_user):
    asker, members, gids = world(db, make_user, n=2)
    qid = ask(client, db, asker)
    respond(client, members[0], gids[0], **FAILED)
    r = client.post("/v1/tally/questions", json={"text": Q + " At 4 degrees.", "replaces": qid}, headers=auth(members[1]))
    assert r.status_code == 404  # not theirs
    new = ask(client, db, asker, text=Q + " At 4 degrees.", replaces=qid)
    assert client.get(f"/v1/tally/questions/{qid}", headers=auth(asker)).status_code == 404
    assert [i["question"] for i in inbox(client, members[0], gids[0])] == [Q + " At 4 degrees."]
    assert db.scalars(select(TallyAnswer)).all() == [] and db.scalars(select(TallyResponder)).all() == []
    assert client.delete(f"/v1/tally/questions/{new}", headers=auth(members[0])).status_code == 404
    assert client.delete(f"/v1/tally/questions/{new}", headers=auth(asker)).status_code == 200
    assert inbox(client, members[0], gids[0]) == []


def test_ai_agents_cannot_ask_or_end(client, db, make_user):
    asker, _, _ = world(db, make_user, n=1)
    qid = ask(client, db, asker)
    bot = make_user("Bot", is_agent=True)
    assert client.post("/v1/tally/questions", json={"text": Q}, headers=auth(bot)).status_code == 403
    assert client.delete(f"/v1/tally/questions/{qid}", headers=auth(bot)).status_code == 403
    unchecked = make_user("Unchecked", adult_confirmed=False)
    assert client.post("/v1/tally/questions", json={"text": Q}, headers=auth(unchecked)).status_code == 403
    assert db.get(User, asker.id) is not None
