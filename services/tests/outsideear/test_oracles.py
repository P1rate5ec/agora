"""Nothing either side can do, see or time says who is behind a pen name."""
import json
import re
from datetime import UTC, datetime, timedelta

import pytest

from agora.core.models import User
from agora.modules.moderation import api as mod_api
from agora.modules.moderation.models import Block
from agora.modules.outsideear import lifecycle, timing
from agora.modules.outsideear.models import Conversation, EarRequest, Offer
from agora.modules.profile.models import Persona
from tests.conftest import auth
from tests.outsideear.helpers import SITUATION, _ask, _match, notices

V = "/v1/outsideear"


def _block(db, a, b):
    db.add(Block(blocker_id=a.id, blocked_id=b.id))
    db.commit()


def test_blocking_a_suspect_changes_nothing_the_blocker_can_see(client, world, db, make_user):
    """The same adviser, once with a block on the asker and once on a bystander: identical answers all the way."""
    w = world
    seen = []
    clean = w["adv"]["clean"]
    for suspect in (make_user("Bystander"), w["req"]):
        _ask(client, w)
        off = client.get(f"{V}/offers", headers=auth(clean)).json()[0]
        _block(db, clean, suspect)
        r = client.post(f"{V}/offers/{off['offer_id']}/respond", json={"accept": True}, headers=auth(clean))
        cid = r.json()["conversation_id"]
        m = client.post(f"{V}/conversations/{cid}/messages", json={"body": "Hello"}, headers=auth(clean))
        view = client.get(f"{V}/conversations/{cid}", headers=auth(clean)).json()
        seen.append((r.status_code, r.json()["status"], m.status_code, view["status"], len(view["messages"]), sorted(view)))
        db.query(Block).delete()
        db.commit()
    assert seen[0] == seen[1] == (200, "accepted", 201, "open", 1, seen[0][5])


def test_a_requester_who_blocks_a_suspected_adviser_learns_nothing(client, world, db):
    cid, clean = _match(client, world)
    _block(db, world["req"], clean)
    r = client.post(f"{V}/conversations/{cid}/messages", json={"body": "Hi"}, headers=auth(world["req"]))
    assert r.status_code == 201
    assert client.get(f"{V}/conversations/{cid}", headers=auth(world["req"])).json()["status"] == "open"


def test_people_who_blocked_each_other_before_are_never_matched(client, world, db):
    _block(db, world["req"], world["adv"]["clean"])
    _ask(client, world)
    assert client.get(f"{V}/offers", headers=auth(world["adv"]["clean"])).json() == []


def test_an_offer_arrives_after_a_random_delay_with_a_neutral_notice(client, world, db, monkeypatch):
    monkeypatch.setattr(timing, "OFFER_DELAY", (20, 240))
    _ask(client, world)
    clean = world["adv"]["clean"]
    off = db.query(Offer).filter_by(adviser_id=clean.id).one()
    wait = timing.aware(off.visible_at) - datetime.now(UTC)
    assert timedelta(minutes=19) < wait < timedelta(minutes=260)
    assert timing.aware(off.visible_at).minute % 15 == 0 and timing.aware(off.visible_at).second == 0
    assert client.get(f"{V}/offers", headers=auth(clean)).json() == []
    early = client.post(f"{V}/offers/{off.id}/respond", json={"accept": True}, headers=auth(clean))
    assert (early.status_code, early.json()) == (404, {"detail": "not found"})
    lifecycle.tick(db)
    db.commit()
    assert notices(db, clean) == []
    lifecycle.tick(db, timing.aware(off.visible_at) + timedelta(minutes=1))
    db.commit()
    [n] = notices(db, clean)
    assert (n.title, n.body or "", n.data or {}) == ("You have a private update", "", {})


def test_delays_vary():
    assert len({timing.later((20, 240)) for _ in range(60)}) > 4


def test_both_sides_get_the_same_notice_and_only_one_until_they_look(client, world, db):
    cid, clean = _match(client, world)
    for body in ("One", "Two"):
        client.post(f"{V}/conversations/{cid}/messages", json={"body": body}, headers=auth(world["req"]))
        db.expire_all()
        lifecycle.tick(db)
        db.commit()
    adviser, asker = notices(db, clean), notices(db, world["req"])
    # The adviser: the offer (delivered by the same tick) and one message notice; the asker: the match.
    assert {(n.kind, n.title) for n in adviser + asker} == {(lifecycle.KIND, lifecycle.TITLE)}
    assert len(asker) == 1 and len(adviser) == 1  # the offer was accepted before the tick, so only the message shows
    client.get(f"{V}/conversations/{cid}", headers=auth(clean))
    client.post(f"{V}/conversations/{cid}/messages", json={"body": "Three"}, headers=auth(world["req"]))
    db.expire_all()
    lifecycle.tick(db)
    db.commit()
    assert len(notices(db, clean)) == 2


@pytest.mark.parametrize("pen", [False, True])
def test_the_pen_name_is_shown_only_when_the_asker_chose_it(client, world, pen):
    w = world
    r = client.post(f"{V}/requests", json={"situation": SITUATION, "topics": "authorship", "named_parties": ["uni-boss.edu"],
                                           "use_pen_name": pen}, headers=auth(w["req"]))
    assert r.status_code == 201
    clean = w["adv"]["clean"]
    off = client.get(f"{V}/offers", headers=auth(clean)).json()[0]
    assert "SmallFinch" not in json.dumps(off)
    cid = client.post(f"{V}/offers/{off['offer_id']}/respond", json={"accept": True}, headers=auth(clean)).json()["conversation_id"]
    shown = client.get(f"{V}/conversations/{cid}", headers=auth(clean)).json()["counterpart"]["pen_name"]
    assert (shown == "SmallFinch") is pen


def test_asking_needs_no_pen_name(client, world, db, make_user):
    u = make_user("Someone New", email="new@inst-new.org")
    r = client.post(f"{V}/requests", json={"situation": SITUATION, "topics": "authorship"}, headers=auth(u))
    assert r.status_code == 201


def _get_routes(client):
    return [p for p, ops in client.app.openapi()["paths"].items() if p.startswith(V) and "/admin/" not in p for m in ops if m == "get"]


def test_sweep_of_every_route_from_both_sides(client, world, db):
    """Call every Outside Ear route as the asker and as the adviser; no answer (body or header) may carry anything
    that identifies the other person, their other pen name, or the ids that link the two."""
    w = world
    cid, clean = _match(client, w, parties=("Big Boss",))
    req = w["req"]
    conv = db.get(Conversation, cid)
    rid = conv.request_id
    oid = db.query(Offer).filter_by(adviser_id=clean.id).one().id
    client.post(f"{V}/conversations/{cid}/messages", json={"body": "Hello from the adviser"}, headers=auth(clean))
    client.post(f"{V}/conversations/{cid}/messages", json={"body": "Hello from the asker"}, headers=auth(req))
    pen = {p.user_id: p for p in db.query(Persona).all()}
    secret = {
        "adviser": [req.id, req.email, req.display_name, req.orcid, pen[req.id].id, "SmallFinch", rid, "Big Boss", "uni-a.edu", "phd"],
        "asker": [clean.id, clean.email, clean.display_name, pen[clean.id].id, oid],
    }
    bodies = {"/messages": {"body": "And another"}, "/respond": {"accept": True}, "/report": {"reason": "other", "include_messages": True},
              "/thanks/profile": {"accept": False}, "/thanks": {"text": "Thank you"}, "/adviser": {"topics": ["authorship"]},
              "/requests": {"situation": SITUATION, "topics": "authorship"}}
    called = 0
    paths = client.app.openapi()["paths"]
    # Closing and leaving come last; both sides run every route.
    order = sorted((p for p in paths if p.startswith(V) and "/admin/" not in p), key=lambda p: (p.endswith("/close"), p.endswith("/adviser"), p))
    for path in order:
        for method in paths[path]:
            url = path.replace("{conv_id}", cid).replace("{request_id}", rid).replace("{offer_id}", oid)
            assert "{" not in url
            body = next((b for end, b in bodies.items() if path.endswith(end)), {})
            for side, who in (("asker", req), ("adviser", clean)):
                r = client.request(method.upper(), url, headers=auth(who), **({} if method == "get" else {"json": body}))
                assert r.status_code < 500, (method, path, r.text)
                text = (r.text + json.dumps(dict(r.headers))).lower()
                for s in secret[side]:
                    assert s.lower() not in text, (side, method, path, s)
                called += 1
    assert called >= 30


def test_no_time_of_day_reaches_the_other_side(client, world):
    cid, clean = _match(client, world)
    client.post(f"{V}/conversations/{cid}/messages", json={"body": "Hello"}, headers=auth(world["req"]))
    for path in _get_routes(client):
        if "{" in path and "{conv_id}" not in path:
            continue
        for who in (clean, world["req"]):
            text = client.get(path.replace("{conv_id}", cid), headers=auth(who)).text
            assert not re.search(r"\d\d:\d\d:\d\d", text), path


def test_the_asker_is_not_told_that_nobody_fits(client, world, db):
    """While the search runs, "nobody right now" would say something about who the advisers are."""
    every = ["boss@uni-boss.edu", "inst-clean.org"]
    view = _ask(client, world, parties=every)
    assert db.get(EarRequest, view["id"]).status == "no_match"
    assert view["status"] == "matching" and "offer" not in json.dumps(view).lower().replace(view["framing"].lower(), "")
    row = db.get(EarRequest, view["id"])
    row.search_until = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()
    after = client.get(f"{V}/requests/{view['id']}", headers=auth(world["req"])).json()
    assert after["status"] == "no_match" and after["can_ask_again"]


def test_a_closed_conversation_looks_the_same_whatever_ended_it(client, world, db):
    from agora.core import events

    views = []
    for how in ("close", "delete", "ban"):
        cid, clean = _match(client, world)
        client.post(f"{V}/conversations/{cid}/messages", json={"body": "Hello"}, headers=auth(clean))
        if how == "close":
            client.post(f"{V}/conversations/{cid}/close", headers=auth(world["req"]))
        else:
            events.publish(db, "user.banned" if how == "ban" else "user.deleted", {"user_id": world["req"].id})
            db.commit()
            lifecycle.tick(db)
            db.commit()
        v = client.get(f"{V}/conversations/{cid}", headers=auth(clean)).json()
        name = v["counterpart"]["pen_name"]
        assert re.fullmatch(r"[A-Z][a-z]+ [A-Z][a-z]+ \d\d", name)
        views.append({k: v[k] for k in ("status", "messages", "situation", "ends_on", "erased_on", "thanks")} | {"keys": sorted(v)})
    assert views[0]["status"] == "closed" and views[0]["messages"] == []
    assert views[0] == views[1] == views[2]


def test_a_suspension_does_not_close_the_conversation_at_the_same_moment(client, world, db, monkeypatch):
    from agora.core import events

    monkeypatch.setattr(timing, "END_DELAY", (60, 1440))
    cid, clean = _match(client, world)
    events.publish(db, "user.banned", {"user_id": world["req"].id})
    db.commit()
    lifecycle.tick(db)
    db.commit()
    assert client.get(f"{V}/conversations/{cid}", headers=auth(clean)).json()["status"] == "open"
    lifecycle.tick(db, datetime.now(UTC) + timedelta(days=2))
    db.commit()
    assert client.get(f"{V}/conversations/{cid}", headers=auth(clean)).json()["status"] == "closed"


def test_ai_agents_cannot_read_or_write(client, world, db):
    cid, clean = _match(client, world)
    db.get(User, clean.id).is_agent = True
    db.commit()
    for path in _get_routes(client):
        if path.endswith("/resources"):
            continue
        r = client.get(path.replace("{conv_id}", cid).replace("{request_id}", "x"), headers=auth(clean))
        assert r.status_code == 403, path


def test_moderation_check_failure_is_not_a_pass(client, world, monkeypatch, db):
    def boom(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(mod_api, "may_reach", boom)
    with pytest.raises(RuntimeError):
        client.post(f"{V}/requests", json={"situation": SITUATION, "topics": "authorship"}, headers=auth(world["req"]))
    assert db.query(Offer).count() == 0
