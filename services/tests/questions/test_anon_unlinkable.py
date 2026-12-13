"""Third-pass audit P2-2 and P2-10: a viewer's mutes and blocks (and who they may reach) never change what they see
of anonymous content, while a blocked writer still cannot use anonymity to reach the person who blocked them."""
from __future__ import annotations

from agora.modules.moderation import safety
from agora.modules.moderation import service as mod_service
from tests.conftest import auth
from tests.questions.helpers import BASE, answer, ask, connect, get, listing, notes, teen


def _snapshot(client, viewer, qids: list[str]) -> dict:
    """Everything a viewer can observe about the threads: detail ids and counts, list ids and counts, search."""
    out: dict = {"list": sorted(x["id"] for x in listing(client, viewer)), "pages": {}}
    for qid in qids:
        r = client.get(f"{BASE}/{qid}", headers=auth(viewer))
        if r.status_code != 200:
            out["pages"][qid] = r.status_code
            continue
        d = r.json()

        def ids(items):
            return [(i["id"], i["can"]["reply"], ids(i["replies"])) for i in items]

        out["pages"][qid] = (d["answer_count"], ids(d["answers"]), ids(d["replies"]), d["can"]["answer"])
    s = client.get("/v1/search", params={"q": "kelp bleaching", "type": "questions"}, headers=auth(viewer)).json()
    out["search"] = sorted(x["id"] for x in s.get("results", []))
    out["similar"] = client.get(f"{BASE}/similar", params={"title": "kelp bleaching tanks"},
                                headers=auth(viewer)).json()["items"]
    return out


def test_mute_or_block_of_the_true_author_never_changes_anonymous_content(client, db, make_user):
    asker, secret, decoy, snoop = make_user("Asker"), make_user("Secret"), make_user("Decoy"), make_user("Snoop")
    named = ask(client, asker, title="Is our lab's kelp bleaching data handling compliant?")
    answer(client, secret, named["id"], anonymous=True)
    answer(client, decoy, named["id"], body="Named answer by the decoy here")
    anon_q = ask(client, secret, title="Who signs off kelp bleaching tanks data?", anonymous=True)
    answer(client, decoy, anon_q["id"], body="The PI does, usually")
    qids = [named["id"], anon_q["id"]]
    before = _snapshot(client, snoop, qids)
    assert len(before["list"]) == 2 and before["pages"][named["id"]][0] == 2
    for target in (secret, decoy):
        safety.mute(db, snoop.id, target.id)
        db.commit()
        muted = _snapshot(client, snoop, qids)
        safety.unmute(db, snoop.id, target.id)
        db.commit()
        if target is secret:
            assert muted == before  # muting the anonymous author changes nothing the viewer can see
    mod_service.block(db, snoop.id, secret.id)
    db.commit()
    assert _snapshot(client, snoop, qids) == before
    # Named content still follows blocks and mutes as before.
    mod_service.block(db, snoop.id, decoy.id)
    db.commit()
    after = _snapshot(client, snoop, qids)
    assert after["pages"][named["id"]][1] != before["pages"][named["id"]][1]


def test_blocked_writer_cannot_reach_the_blocker_through_anonymity(client, db, make_user):
    blocker, blocked, other = make_user("Blocker"), make_user("Blocked"), make_user("Other")
    q = ask(client, other, title="Which buffer works for kelp extractions?")
    mine = answer(client, blocker, q["id"], anonymous=True)["post_id"]
    anon_q = ask(client, blocker, title="Is it normal for a PI to sit on kelp data?", anonymous=True)
    mod_service.block(db, blocker.id, blocked.id)
    db.commit()
    before = notes(db, blocker)
    # The blocked person can't tell the post is the blocker's: same answer as for anyone else.
    r1 = client.post(f"{BASE}/{q['id']}/posts", json={"body": "Following you here", "parent_id": mine,
                                                       "anonymous": True}, headers=auth(blocked))
    r2 = client.post(f"{BASE}/{anon_q['id']}/posts", json={"body": "I know who you are"}, headers=auth(blocked))
    assert (r1.status_code, r2.status_code) == (201, 201)
    # ... but the blocker never sees it, is never told, and no count gives it away.
    page = get(client, blocker, q["id"])
    assert page["answers"][0]["replies"] == []
    own = get(client, blocker, anon_q["id"])
    assert own["answers"] == [] and own["answer_count"] == 0
    assert len(notes(db, blocker)) == len(before)
    # Everyone else (and the writer) sees the reply as normal.
    assert len(get(client, other, q["id"])["answers"][0]["replies"]) == 1
    assert len(get(client, blocked, anon_q["id"])["answers"]) == 1
    # Blocking later never hides what the blocker could already see (no oracle on old anonymous posts).
    late = make_user("Late")
    answer(client, late, anon_q["id"], body="Talk to the ombudsperson", anonymous=True)
    assert len(get(client, blocker, anon_q["id"])["answers"]) == 1
    mod_service.block(db, blocker.id, late.id)
    db.commit()
    assert len(get(client, blocker, anon_q["id"])["answers"]) == 1


def test_reply_flag_on_anonymous_posts_does_not_depend_on_the_author(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")  # a younger member (13-17) is a member only while the minimum is 13
    kid, kid2, adult, peer = teen(make_user, "Kid"), teen(make_user, "Kid2"), make_user("Adult"), teen(make_user, "Peer")
    connect(db, kid2, adult)
    q = ask(client, kid2, title="How do I culture kelp at school?")
    by_adult = answer(client, adult, q["id"], body="Use a cold room", anonymous=True)["post_id"]
    by_peer = answer(client, peer, q["id"], body="We used a fridge", anonymous=True)["post_id"]
    page = get(client, kid, q["id"])
    flags = {a["id"]: a["can"]["reply"] for a in page["answers"]}
    assert flags[by_adult] == flags[by_peer] is True
    before = notes(db, adult)
    r = client.post(f"{BASE}/{q['id']}/posts", json={"body": "Thanks!", "parent_id": by_adult}, headers=auth(kid))
    assert r.status_code == 201
    # Contact rule still holds: the adult stranger never sees the younger member's reply nor gets a notification.
    mine = [a for a in get(client, adult, q["id"])["answers"] if a["id"] == by_adult]
    assert mine and mine[0]["replies"] == []
    assert len(notes(db, adult)) == len(before)
