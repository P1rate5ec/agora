"""Votes bind to words, only members count, a long canon stays readable, and staff can act on reports."""
from sqlalchemy import select

from agora.core import events, groups
from agora.modules.staffaudit.models import StaffAccess
from agora.modules.tickles import api as t_api
from agora.modules.tickles.models import TickleCanon, TickleProposal
from tests.conftest import auth
from tests.tickles.test_tickles import mk, propose, vote, world  # noqa: F401
from tests.tickles.test_tickles_more import accept, get


def test_a_vote_is_for_the_words_that_were_read(client, world):  # noqa: F811
    g, (a, b, *_), _ = world
    tid = mk(client, g, a)
    p = propose(client, tid, a, "Harmless words.")
    client.put(f"/v1/tickles/proposals/{p['id']}", json={"text": "Entirely different words."}, headers=auth(a))
    url = f"/v1/tickles/proposals/{p['id']}/vote"
    r = client.post(url, json={"vote": "yes", "version": p["version"]}, headers=auth(b))
    assert r.status_code == 409 and "read it again" in r.json()["detail"]
    now = client.get(f"/v1/tickles/{tid}/proposals", headers=auth(b)).json()["items"][0]
    assert now["yes"] == 0
    assert client.post(url, json={"vote": "yes", "version": now["version"]}, headers=auth(b)).json()["yes"] == 1


def test_long_canon_comes_in_pages(client, db, world):  # noqa: F811
    g, (a, b, *_), stranger = world
    tid = mk(client, g, a)
    db.add_all([TickleCanon(tickle_id=tid, position=i, text=f"entry {i}", author_id=a.id, proposal_id=f"p{i}")
                for i in range(1, 231)])
    db.commit()
    t = get(client, tid, b)
    assert len(t["canon"]) == 100 and t["canon_total"] == 230
    seen, after = [e["position"] for e in t["canon"]], t["canon_next"]
    while after:
        page = client.get(f"/v1/tickles/{tid}/canon?after={after}", headers=auth(b)).json()
        seen, after = seen + [e["position"] for e in page["items"]], page["next_after"]
    assert seen == list(range(1, 231))
    assert client.get(f"/v1/tickles/{tid}/canon", headers=auth(stranger)).status_code == 404


def test_people_who_left_stop_counting_in_the_meter(client, db, world):  # noqa: F811
    g, (a, b, c, d), _ = world
    tid = mk(client, g, a, kind="scifi_real")
    for u, score in ((a, 0), (b, 0), (c, 10), (d, 10)):
        client.post(f"/v1/tickles/{tid}/reality", json={"score": score}, headers=auth(u))
    ev = client.post(f"/v1/tickles/{tid}/evidence", json={"url": "https://example.org/a", "title": "A study",
                                                          "note": "", "direction": "toward"}, headers=auth(a)).json()
    eid = ev["items"][0]["id"]
    client.post(f"/v1/tickles/evidence/{eid}/verdict", json={"verdict": "holds"}, headers=auth(c))
    assert get(client, tid, a)["reality_meter"] == {"median": 5, "count": 4}
    for u in (c, d):
        groups.remove_member(db, g.id, u.id)
    db.commit()
    now = get(client, tid, a)
    assert now["reality_meter"] == {"median": 0, "count": 2} and now["evidence"][0]["holds"] == 0


def test_the_hourly_job_recounts_after_a_missed_departure(client, db, world, make_user, monkeypatch):  # noqa: F811
    g, (a, b, c, d), _ = world
    for i in range(2):
        groups.add_member(db, g.id, make_user(f"X{i}").id)
    db.commit()
    tid = mk(client, g, a)  # 6 members: 3 yes needed
    p = propose(client, tid, a)
    vote(client, p["id"], a)
    vote(client, p["id"], b)
    with monkeypatch.context() as m:  # the module is off: nobody hears the departures
        m.setattr(events, "publish", lambda *x, **k: None)
        for u in (c, d):
            groups.remove_member(db, g.id, u.id)
        db.commit()
    assert db.get(TickleProposal, p["id"], populate_existing=True).status == "open"
    assert t_api.expire_due(db) == 1
    assert db.get(TickleProposal, p["id"], populate_existing=True).status == "accepted"


def test_staff_queue_keep_and_remove(client, db, world, make_user):  # noqa: F811
    g, (a, b, c, _), _ = world
    staff = make_user("Staff")
    mod, queue = auth(staff, "moderator"), "/v1/tickles/moderation/queue"
    tid = mk(client, g, a)
    accept(client, tid, a, (a, b), "A cruel line.")
    other = propose(client, tid, b, "A fine line.")
    entry = get(client, tid, a)["canon"][0]["id"]

    def report(u, target, target_id):
        r = client.post("/v1/tickles/report", json={"target": target, "target_id": target_id, "reason": "harassment",
                                                     "details": ""}, headers=auth(u))
        assert r.status_code < 300, r.text

    for u in (b, c, c, c):  # one person asking three times counts once
        report(u, "canon", entry)
    report(c, "proposal", other["id"])
    rows = client.get(queue, headers=mod).json()
    assert [(r["target_id"], r["reports"], r["text"]) for r in rows] == [(entry, 2, "A cruel line."), (other["id"], 1, "A fine line.")]
    assert c.id not in str(rows)
    for u in (a, c):
        assert client.get(queue, headers=auth(u)).status_code == 403
        assert client.post("/v1/tickles/moderation/remove", json={"target": "canon", "target_id": entry},
                           headers=auth(u)).status_code == 403
    act = {"target": "canon", "target_id": entry, "reason": "harassment of a member"}
    assert client.post("/v1/tickles/moderation/remove", json=act, headers=mod).status_code == 204
    assert client.post("/v1/tickles/moderation/keep", json={"target": "proposal", "target_id": other["id"]}, headers=mod).status_code == 204
    assert client.get(queue, headers=mod).json() == []
    page = get(client, tid, a)["canon"][0]
    assert page["removed"] and "cruel" not in str(page)
    kinds = set(db.scalars(select(StaffAccess.action)))
    assert {"tickles.remove", "tickles.keep", "tickles.reported_view"} <= kinds
    report(b, "proposal", other["id"])  # a later report brings it back
    assert len(client.get(queue, headers=mod).json()) == 1
