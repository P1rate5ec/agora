"""Who may do what, on every route: outsiders, ex-members, plain members, agents, blocked people, invited people."""
import pytest

from agora.core.groups import add_member, remove_member
from agora.modules.neutralground import provider
from tests.neutralground.support import Http, sha, two_groups


@pytest.fixture
def w(db, make_user):
    provider.set_provider(provider.FakeGroundProvider(job=lambda i, c: {"sum.txt": b"3"}))
    yield two_groups(db, make_user)
    provider.set_provider(None)


@pytest.fixture
def h(client):
    return Http(client)


def _world(h, w):
    sid = h.room(w)
    h.bring(w.a, w.ga, sid, "x.csv", b"1")
    item = h.get(w.a, f"/sessions/{sid}")["my_manifest"][0]["item_id"]
    done = h.propose(w.a, sid)["run_id"]
    h.ok(w.b, f"/runs/{done}/approve")
    eid = h.runs(w.a, sid)[0]["outputs"][0]["export_id"]
    return sid, item, h.propose(w.a, sid)["run_id"], eid


def _routes(w, sid, item, rid, eid):
    s = f"/sessions/{sid}"
    return [("GET", s, None), ("POST", f"{s}/accept", {}), ("POST", f"{s}/cancel", None), ("POST", f"{s}/wipe", None),
            ("POST", f"{s}/manifest", {"group_id": w.ga.id, "items": [{"name": "n", "sha256": "a" * 64}]}),
            ("DELETE", f"{s}/manifest/{item}", None), ("POST", f"{s}/inputs?group_id={w.ga.id}&name=x.csv", None),
            ("POST", f"{s}/exports", {"artifact_name": "n", "sha256": "a" * 64}), ("GET", f"{s}/audit", None),
            ("POST", f"{s}/runs", {"program": "print(1)"}), ("GET", f"{s}/runs", None),
            ("POST", f"/runs/{rid}/approve", None), ("POST", f"/runs/{rid}/decline", None),
            ("GET", f"/exports/{eid}", None), ("POST", f"/exports/{eid}/sign", None),
            ("POST", f"/exports/{eid}/decline", None), ("GET", f"/exports/{eid}/content", None)]


def test_outsiders_and_ex_members_get_the_same_404_as_for_nothing(h, w, db):
    ids = _world(h, w)
    remove_member(db, w.ga.id, w.am.id)
    db.commit()
    real, none = _routes(w, *ids), _routes(w, "nope", "nope", "nope", "nope")
    for who in (w.out, w.am):
        for (m, path, body), (_, missing, _b) in zip(real, none, strict=True):
            r, r0 = h.call(m, who, path, body), h.call(m, who, missing, body)
            assert r.status_code == r0.status_code == 404 and r.json()["detail"] == r0.json()["detail"], (m, path, r.text)
    assert h.get(w.out, "/sessions") == []


def test_plain_members_load_and_look_but_do_not_decide(h, w):
    sid, item, rid, eid = _world(h, w)
    for path in (f"/sessions/{sid}/wipe", f"/runs/{rid}/approve", f"/runs/{rid}/decline", f"/exports/{eid}/sign",
                 f"/exports/{eid}/decline"):
        assert h.code(w.bm, path) == 403, path
    assert h.code(w.bm, f"/sessions/{sid}/runs", {"program": "print(1)"}) == 403
    v = h.get(w.bm, f"/sessions/{sid}")
    assert v["i_am_admin"] is False and v["decides_for"] is None and v["waiting_for_me"] == []
    assert h.code(w.bm, f"/sessions/{sid}/manifest/{item}", method="DELETE") == 404  # the other group's file


def test_agents_never_decide(h, w, db, make_user):
    from tests.neutralground.support import make_admin

    sid, _item, rid, eid = _world(h, w)
    bot = make_user("bot", is_agent=True, owner_user_id=w.b.id)
    w.gb.ai_policy = "read"
    db.add(w.gb)
    db.flush()
    make_admin(db, w.gb.id, bot.id)
    db.commit()
    for path in (f"/sessions/{sid}/wipe", f"/sessions/{sid}/accept", f"/sessions/{sid}/cancel", f"/runs/{rid}/approve",
                 f"/runs/{rid}/decline", f"/exports/{eid}/sign", f"/exports/{eid}/decline"):
        assert h.code(bot, path) == 403, path
    assert h.code(bot, f"/sessions/{sid}/runs", {"program": "print(1)"}) == 403


def test_the_other_side_sees_counts_and_no_people(h, w):
    sid = h.room(w)
    h.bring(w.am, w.ga, sid, "patients-ward-7.csv", b"1")
    h.bring(w.am, w.ga, sid, "shared-name.csv", b"2", name_shared=True)
    ex = h.ok(w.am, f"/sessions/{sid}/exports", {"artifact_name": "paper.pdf", "sha256": sha(b"p")})
    v, log = h.get(w.b, f"/sessions/{sid}"), h.get(w.b, f"/sessions/{sid}/audit")
    text = str(v) + str(log) + str(h.get(w.b, f"/exports/{ex['export_id']}"))
    assert "patients" not in text and sha(b"1") not in text and sha(b"2") not in text and w.am.id not in text
    assert v["manifest_counts"][w.ga.id] == v["staged_counts"][w.ga.id] == 2 and v["other_names"] == ["shared-name.csv"]
    assert w.am.id in str(h.get(w.a, f"/sessions/{sid}/audit"))  # their own group sees who did what


def test_a_private_groups_name_is_told_only_after_it_accepts(h, w):
    body = {"group_a_id": w.ga.id, "group_b_id": w.gb.id}
    v = h.ok(w.a, "/sessions", body)
    assert [g["name"] for g in v["groups"]] == ["Lab A", None]
    assert [g["name"] for g in h.get(w.b, f"/sessions/{v['session_id']}")["groups"]] == ["Lab A", "Lab B"]
    h.ok(w.b, f"/sessions/{v['session_id']}/accept")
    assert [g["name"] for g in h.get(w.a, f"/sessions/{v['session_id']}")["groups"]] == ["Lab A", "Lab B"]


def _connect(db, a, b):
    from agora.modules.requests.models import Connection

    x, y = sorted((a.id, b.id))
    db.add(Connection(user_a=x, user_b=y))
    db.commit()


def test_inviting_a_person_who_picks_the_group(h, w, db):
    body = {"group_a_id": w.ga.id, "invite_user_id": w.b.id}
    assert h.code(w.a, "/sessions", body) == 400  # not connected
    _connect(db, w.a, w.b)
    v = h.ok(w.a, "/sessions", body)
    sid = v["session_id"]
    assert v["group_b_id"] is None and h.code(w.b2, f"/sessions/{sid}", method="GET") == 404
    mine = h.get(w.b, "/sessions")
    assert [s["session_id"] for s in mine] == [sid] and mine[0]["invited"] and mine[0]["waiting_for_me"] == ["accept"]
    assert h.code(w.b, f"/sessions/{sid}/accept") == 400  # which group?
    assert h.code(w.b, f"/sessions/{sid}/accept", {"group_id": w.ga.id}) == 403
    assert h.ok(w.b, f"/sessions/{sid}/accept", {"group_id": w.gb.id})["status"] == "open"
    assert h.get(w.b2, f"/sessions/{sid}")["group_b_id"] == w.gb.id


def test_an_invited_person_can_decline_and_then_sees_nothing(h, w, db):
    _connect(db, w.a, w.out)
    sid = h.ok(w.a, "/sessions", {"group_a_id": w.ga.id, "invite_user_id": w.out.id})["session_id"]
    assert h.ok(w.out, f"/sessions/{sid}/cancel")["status"] == "cancelled"
    assert h.get(w.out, "/sessions") == [] and h.code(w.out, f"/sessions/{sid}", method="GET") == 404
    assert h.get(w.a, f"/sessions/{sid}")["status"] == "cancelled"


def test_blocks(h, w, db):
    from agora.modules.moderation.models import Block

    db.add(Block(blocker_id=w.b.id, blocked_id=w.a.id))
    db.commit()
    sid = h.ok(w.a, "/sessions", {"group_a_id": w.ga.id, "group_b_id": w.gb.id})["session_id"]
    refused = h.call("POST", w.b, f"/sessions/{sid}/accept")
    assert refused.status_code == 409 and "block" not in refused.text  # it does not say why
    assert h.ok(w.b2, f"/sessions/{sid}/accept")["status"] == "open"  # another admin may


def test_proposals_are_limited(h, w):
    body = {"group_a_id": w.ga.id, "group_b_id": w.gb.id}
    ids = [h.ok(w.a, "/sessions", body)["session_id"] for _ in range(5)]
    assert h.code(w.a, "/sessions", body) == 409
    h.ok(w.a, f"/sessions/{ids[0]}/cancel")
    h.ok(w.a, "/sessions", body)
    assert h.code(w.a, "/sessions", {**body, "meta": {"x": "y" * 5000}}) == 400
    assert h.code(w.a, "/sessions", {"group_a_id": w.ga.id}) == 400
    page = h.get(w.b, "/sessions?limit=2&offset=1")
    assert len(page) == 2 and len(h.get(w.b, "/sessions")) == 6


def test_listing_is_a_fixed_number_of_queries(h, w, db):
    from sqlalchemy import event

    body = {"group_a_id": w.ga.id, "group_b_id": w.gb.id}
    n = []
    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", lambda *a: n.append(1))
    h.ok(w.a, "/sessions", body)
    n.clear()
    h.get(w.b, "/sessions")
    one = len(n)
    for _ in range(4):
        h.ok(w.a, "/sessions", body)
    n.clear()
    h.get(w.b, "/sessions")
    assert len(n) == one


def test_someone_in_both_groups_loads_for_either_but_decides_for_neither(h, w, db):
    sid, _item, _rid, eid = _world(h, w)
    add_member(db, w.gb.id, w.a2.id)
    db.commit()
    h.bring(w.a2, w.gb, sid, "from-b.csv", b"9")
    assert h.runs(w.a, sid)[1]["status"] == "outdated"
    assert h.code(w.a2, f"/exports/{eid}/sign") == 403
    assert h.code(w.a2, f"/sessions/{sid}/wipe") == 200
