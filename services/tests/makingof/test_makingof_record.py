"""What the record says (plain words, the right dates, this paper only), own dead ends, and the list of stories."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from agora.core import events, groups
from agora.core.models import EventLog
from agora.modules.makingof import timeline
from agora.modules.makingof.models import MakingofStory
from tests.conftest import auth
from tests.makingof.test_makingof_lifecycle import cite_all, get, new, world  # noqa: F401


def paper(client, w, title, **extra):
    r = client.post("/v1/publishing/manuscripts", headers=auth(w.ada),
                    json={"group_id": w.g.id, "title": title, "abstract": "a", "content": title, **extra})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_the_record_is_in_plain_words(client, db, world):  # noqa: F811
    w = world
    mid = paper(client, w, "Tides", ledger_subject_id="p1")
    items, _ = timeline.collect(db, w.g.id, w.ada.id, mid)
    labels = [i["label"] for i in items]
    assert "The group was started" in labels and "Idea: first idea about tides" in labels
    text = " ".join(labels)
    for code in ("sha256", "group.created", "Group milestone", "_"):
        assert code not in text, text


def test_a_preprint_is_dated_when_it_was_posted_and_other_papers_stay_out(client, db, world, monkeypatch):  # noqa: F811
    w = world
    mid, other = paper(client, w, "Tides"), paper(client, w, "Other")
    posted = datetime.now(UTC) + timedelta(days=30)
    for m in (mid, other):
        events.publish(db, "publishing.preprint_posted", {"manuscript_id": m, "doi": f"10.5555/{m[:6]}", "group_id": w.g.id})
    db.flush()
    for e in db.query(EventLog).filter_by(type="publishing.preprint_posted"):
        e.created_at = posted
    from agora.modules.publishing import api as pub

    real = pub.manuscript_facts
    monkeypatch.setattr(pub, "manuscript_facts", lambda *a: {**real(*a), "doi": "10.5555/mine"})
    items, _ = timeline.collect(db, w.g.id, w.ada.id, mid)
    pre = [i for i in items if "preprint" in i["label"].lower()]
    assert [i["label"] for i in pre] == ["Preprint posted with DOI 10.5555/mine"]
    assert pre[0]["at"][:10] == posted.date().isoformat()
    group_wide, _ = timeline.collect(db, w.g.id, w.ada.id)
    assert [i["label"] for i in group_wide].count("The group posted a preprint") == 2


def test_the_post_does_not_repeat_a_date(client, world, fake_llm):  # noqa: F811
    fake_llm.responder = lambda s, m: "no json"
    s = new(client, world)
    day = s["timeline"][0]["at"][:10]
    assert all(line.count(day) <= 1 for line in s["preview"].splitlines())


def test_own_dead_ends_are_found_on_a_busy_board(client, db, world, make_user):  # noqa: F811
    from agora.modules.feed import deadends

    mine = deadends.create(db, world.ada.id, "My old failure", "secret body", [], "private")
    for n in range(60):
        deadends.create(db, world.alan.id, f"Public {n}", "x", [], "public")
    db.commit()
    r = client.get("/v1/makingof/dead-ends", headers=auth(world.ada))
    assert r.json() == [{"id": mine.id, "title": "My old failure"}]
    assert client.get("/v1/makingof/dead-ends", headers=auth(make_user("Bot", is_agent=True))).status_code == 403


def test_the_list_is_not_crowded_out_by_other_groups(client, db, world, fake_llm, make_user):  # noqa: F811
    """The list looked at the newest 500 stories of the whole server and only then for the member's own."""
    cite_all(fake_llm)
    mine = new(client, world)["id"]
    left = new(client, world)["id"]
    stranger = make_user("Someone Else")
    g = groups.create_group(db, "Elsewhere", stranger.id)
    db.get(MakingofStory, left).group_id = g.id  # as for someone who has left the group
    later = datetime.now(UTC) + timedelta(days=1)
    db.add_all([MakingofStory(group_id=g.id, created_by=stranger.id, title=f"S{n}", status="published", created_at=later,
                              required_approvers=[stranger.id]) for n in range(510)])
    db.commit()
    rows = client.get("/v1/makingof/stories", headers=auth(world.ada)).json()
    assert {r["id"] for r in rows} == {mine, left}


def test_two_editors_the_second_is_told(client, world, fake_llm):  # noqa: F811
    cite_all(fake_llm)
    s = new(client, world)
    body = {"claims": s["claims"], "version": s["version"]}
    put = lambda u, title: client.put(f"/v1/makingof/stories/{s['id']}/claims", headers=auth(u), json={**body, "title": title})
    assert put(world.alan, "Alan's title").status_code == 200
    r = put(world.ada, "Ada's title")
    assert r.status_code == 409 and "changed the story" in r.json()["detail"]
    assert get(client, world.ada, s["id"])["title"] == "Alan's title"


def test_everyone_sees_their_own_name_among_the_approvers(client, world, fake_llm):  # noqa: F811
    cite_all(fake_llm)
    s = new(client, world)
    assert next(p["name"] for p in s["people"] if p["me"]) == "Ada Lovett"
