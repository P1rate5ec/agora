"""One test per rule: correcting, withdrawing, privacy after the fact, proof, limits and links."""
from datetime import timedelta

import pytest
from fastapi import HTTPException

from agora.core import events
from agora.core.ids import utcnow
from agora.modules.assists import api, rules, service
from agora.modules.assists.models import Assist
from agora.modules.moderation.models import Block, Mute
from tests.conftest import auth

T = "Reviewed my mixed-effects model and found the missing random slope; that unblocked the whole revision."
T2 = "Corrected: they rewrote the sampling section with me, which unblocked the grant submission on Friday."


def status(fn, *a, **kw) -> int:
    with pytest.raises(HTTPException) as e:
        fn(*a, **kw)
    return e.value.status_code


def post(client, giver, receiver, **extra):
    return client.post("/v1/assists", json={"receiver_id": receiver.id, "text": T} | extra, headers=auth(giver))


def accept(client, aid, receiver, visible=True, **extra):
    return client.post(f"/v1/assists/{aid}/respond", json={"accept": True, "visible": visible} | extra,
                       headers=auth(receiver))


def summary(client, owner, viewer):
    return client.get(f"/v1/assists/user/{owner.id}", headers=auth(viewer))


def test_edit_before_answer_reseals_and_stops_after_answer(client, db, make_user):
    a, b, c = make_user(), make_user(), make_user()
    made = post(client, a, b).json()
    url = f"/v1/assists/{made['id']}"
    assert client.patch(url, json={"text": T2}, headers=auth(b)).status_code == 404
    assert client.patch(url, json={"text": T2}, headers=auth(c)).status_code == 404
    out = client.patch(url, json={"text": T2, "context_kind": "project"}, headers=auth(a)).json()
    assert out["text"] == T2 and out["edited"] and out["sha256"] != made["sha256"]
    assert out["edits_left"] == rules.MAX_EDITS - 1
    assert api.verify(db, made["id"])["ok"]
    # the receiver still has the old text on screen: accepting it is refused
    assert accept(client, made["id"], b, sha256=made["sha256"]).status_code == 409
    assert accept(client, made["id"], b, sha256=out["sha256"]).status_code == 200
    assert client.patch(url, json={"text": T}, headers=auth(a)).status_code == 409


def test_edit_limit(db, make_user):
    a, b = make_user(), make_user()
    row = api.give(db, a.id, b.id, T)
    for i in range(rules.MAX_EDITS):
        service.edit(db, row["id"], a.id, f"{T} ({i})", None, None)
    assert status(service.edit, db, row["id"], a.id, T2, None, None) == 409


def test_withdraw_erases_words_and_keeps_the_limits(client, db, make_user):
    a, b = make_user(), make_user()
    aid = post(client, a, b).json()["id"]
    assert client.post(f"/v1/assists/{aid}/withdraw", headers=auth(b)).status_code == 404
    out = client.post(f"/v1/assists/{aid}/withdraw", headers=auth(a)).json()
    assert out["status"] == "withdrawn" and out["text"] == ""
    assert db.get(Assist, aid).canonical == ""
    assert client.get("/v1/assists/received", headers=auth(b)).json() == []
    assert accept(client, aid, b).status_code == 404
    assert client.get(f"/v1/assists/{aid}/verify", headers=auth(b)).status_code == 404
    assert client.post(f"/v1/assists/{aid}/withdraw", headers=auth(a)).status_code == 409
    assert post(client, a, b).status_code == 409  # no give / withdraw / give loop
    assert api.export_user_data(db, b.id)["assists_received"] == []


def test_withdraw_unflags_the_thank_you_back(db, make_user):
    a, b = make_user(), make_user()
    first = api.give(db, a.id, b.id, T)
    second = api.give(db, b.id, a.id, T)
    service.withdraw(db, first["id"], a.id)
    row = db.get(Assist, second["id"])
    assert row.reciprocal is False and row.weight == 1.0


def test_accept_hides_by_default_and_giver_never_learns_visibility(client, db, make_user):
    a, b, c = make_user(), make_user(), make_user()
    aid = post(client, a, b).json()["id"]
    out = client.post(f"/v1/assists/{aid}/respond", json={"accept": True}, headers=auth(b)).json()
    assert out["visible"] is False
    given = client.get("/v1/assists/given", headers=auth(a)).json()[0]
    assert given["status"] == "accepted" and "visible" not in given
    assert "visible" not in api.export_user_data(db, a.id)["assists_given"][0]
    assert summary(client, b, c).json()["count"] == 0
    assert summary(client, b, a).json()["count"] == 0
    assert client.get(f"/v1/assists/{aid}/verify", headers=auth(c)).status_code == 404
    assert client.post(f"/v1/assists/{aid}/check", json={"text": T}, headers=auth(c)).status_code == 404
    assert accept(client, aid, b).status_code == 409


def test_public_block_has_no_score_and_no_private_flags(client, db, make_user):
    a, b, c = make_user("Giver Example"), make_user(), make_user()
    aid = post(client, a, b, context_id="secret-id").json()["id"]
    accept(client, aid, b)
    s = summary(client, b, c).json()
    assert set(s) == {"user_id", "count", "by_kind", "by_giver_field", "recent", "note"}
    item = s["recent"][0]
    assert item["giver_name"] == "Giver Example"
    for key in ("weight", "same_group", "reciprocal", "context_id", "status", "visible", "sha256"):
        assert key not in item
    mine = client.get("/v1/assists/received", headers=auth(b)).json()[0]
    assert "weight" not in mine and "same_group" not in mine and mine["giver_name"] == "Giver Example"


@pytest.mark.parametrize("who", ["receiver_blocks_giver", "giver_blocks_receiver", "viewer_blocks_giver"])
def test_block_after_the_fact(client, db, make_user, who):
    a, b, c = make_user(), make_user(), make_user()
    aid = post(client, a, b).json()["id"]
    accept(client, aid, b)
    pair = {"receiver_blocks_giver": (b, a), "giver_blocks_receiver": (a, b), "viewer_blocks_giver": (c, a)}[who]
    db.add(Block(blocker_id=pair[0].id, blocked_id=pair[1].id))
    db.commit()
    assert summary(client, b, c).json()["count"] == 0
    assert client.get(f"/v1/assists/{aid}/verify", headers=auth(c)).status_code == 404
    if who != "viewer_blocks_giver":
        assert client.get("/v1/assists/received", headers=auth(b)).json() == []
        assert client.get("/v1/assists/given", headers=auth(a)).json() == []


def test_block_before_answering_stops_the_answer(client, db, make_user):
    a, b = make_user(), make_user()
    aid = post(client, a, b).json()["id"]
    db.add(Block(blocker_id=b.id, blocked_id=a.id))
    db.commit()
    assert accept(client, aid, b).status_code == 404


def test_muted_giver_arrives_silently(client, db, make_user, monkeypatch):
    seen = []
    monkeypatch.setattr(service, "notify", lambda _db, uid, kind, *a, **k: seen.append((uid, kind)))
    a, b = make_user(), make_user()
    db.add(Mute(muter_id=b.id, muted_id=a.id))
    db.commit()
    assert post(client, a, b).status_code == 200  # the writer is not told
    assert seen == []
    assert client.get("/v1/assists/received", headers=auth(b)).json() == []


def test_banned_giver_and_gone_profile(client, db, make_user):
    a, b, c = make_user(), make_user(), make_user()
    aid = post(client, a, b).json()["id"]
    accept(client, aid, b)
    a.status = "banned"
    db.commit()
    assert summary(client, b, c).json()["count"] == 0
    b.status = "banned"
    db.commit()
    assert summary(client, b, c).status_code == 404
    assert client.get("/v1/assists/user/nobody", headers=auth(c)).status_code == 404


def test_deleting_the_giver_removes_it_from_the_receiver(client, db, make_user):
    a, b, c = make_user(), make_user(), make_user()
    aid = post(client, a, b).json()["id"]
    accept(client, aid, b)
    events.publish(db, "user.deleted", {"user_id": a.id})
    db.commit()
    assert summary(client, b, c).json()["count"] == 0
    assert db.get(Assist, aid) is None


def test_verify_catches_altered_text(client, db, make_user):
    a, b, c = make_user(), make_user(), make_user()
    aid = post(client, a, b).json()["id"]
    accept(client, aid, b)
    url = f"/v1/assists/{aid}"
    good = client.get(f"{url}/verify", headers=auth(c)).json()
    assert good["ok"] and good["text_ok"] and good["sealed_at"]
    assert client.post(f"{url}/check", json={"text": f"  {T}\n"}, headers=auth(c)).json() == {"matches": True}
    assert client.post(f"{url}/check", json={"text": T + " and more"}, headers=auth(c)).json() == {"matches": False}
    row = db.get(Assist, aid)
    row.text = T2  # the shown text altered behind the seal
    db.commit()
    v = client.get(f"{url}/verify", headers=auth(c)).json()
    assert v["hash_ok"] and not v["text_ok"] and not v["ok"]
    row.text, row.canonical = T, row.canonical.replace(T, T2)  # the sealed copy altered
    db.commit()
    v = client.get(f"{url}/verify", headers=auth(c)).json()
    assert not v["hash_ok"] and v["seal_ok"] is False and not v["ok"]


def test_outside_ear_giver_is_named_to_the_receiver_only(client, db, make_user):
    a, b, c = make_user("Junior Example"), make_user(), make_user()
    made = api.give(db, a.id, b.id, T, context_kind="outside_ear")
    db.commit()
    accept(client, made["id"], b)
    item = summary(client, b, c).json()["recent"][0]
    assert item["giver_id"] is None and item["giver_name"] == "A member"
    assert item["context_kind"] == "other" and item["can_verify"] is False
    assert client.get(f"/v1/assists/{made['id']}/verify", headers=auth(c)).status_code == 404
    assert client.get("/v1/assists/received", headers=auth(b)).json()[0]["giver_name"] == "Junior Example"
    db.add(Block(blocker_id=c.id, blocked_id=a.id))  # blocking must not reveal who the unnamed writer was
    db.commit()
    assert summary(client, b, c).json()["count"] == 1


@pytest.mark.parametrize("kind", rules.CONTEXT_KINDS)
def test_every_module_kind_is_accepted(db, make_user, kind):
    assert api.give(db, make_user().id, make_user().id, T, context_kind=kind)["context_kind"] == kind


@pytest.mark.parametrize("link", ["https://example.org/a?b=1", "http://example.org", "10.1234/abc.5", "doi:10.1/x"])
def test_good_links(db, make_user, link):
    assert api.give(db, make_user().id, make_user().id, T, link=link)["link"] == link


@pytest.mark.parametrize("link", ["javascript:alert(1)", "https://", "https://user:pw@example.org", "https://localhost/x",
                                  "http://127.0.0.1/x", "http://127.1/x", "https://exa mple.org", "10.0.0.1",
                                  "https://ex\u0430mple.org", "https://example.org/\u202egpj", "https://[::1"])
def test_bad_links(db, make_user, link):
    assert status(api.give, db, make_user().id, make_user().id, T, link=link) == 400


@pytest.mark.parametrize("text", [T + "\u202e", T + "\x00", "x" * 39, "x " * 800])
def test_bad_text(db, make_user, text):
    assert status(api.give, db, make_user().id, make_user().id, text) == 400


def test_limits_route_and_daily_window(client, db, make_user):
    a = make_user()
    for _ in range(rules.PER_DAY):
        assert post(client, a, make_user()).status_code == 200
    assert client.get("/v1/assists/limits", headers=auth(a)).json()["left_today"] == 0
    assert post(client, a, make_user()).status_code == 429
    for row in db.query(Assist).all():
        row.created_at = utcnow() - timedelta(days=2)
    db.commit()
    assert post(client, a, make_user()).status_code == 200


def test_who_cannot(client, db, make_user):
    a, b, agent = make_user(), make_user(), make_user(is_agent=True)
    assert post(client, agent, b).status_code == 403
    assert post(client, a, agent).status_code == 404
    aid = post(client, a, b).json()["id"]
    assert client.post(f"/v1/assists/{aid}/withdraw", headers=auth(agent)).status_code == 403
    assert client.patch(f"/v1/assists/{aid}", json={"text": T2}, headers=auth(agent)).status_code == 403


def test_lists_are_paged(client, db, make_user):
    b = make_user()
    for _ in range(3):
        api.give(db, make_user().id, b.id, T)
    db.commit()
    first = client.get("/v1/assists/received?limit=2", headers=auth(b)).json()
    rest = client.get("/v1/assists/received?limit=2&offset=2", headers=auth(b)).json()
    assert len(first) == 2 and len(rest) == 1 and rest[0]["id"] not in {r["id"] for r in first}
    assert client.get("/v1/assists/received?limit=1000", headers=auth(b)).status_code == 422


def test_proof_of_a_gone_receiver_is_closed_to_others(client, db, make_user):
    a, b, c = make_user(), make_user(), make_user()
    aid = post(client, a, b).json()["id"]
    accept(client, aid, b)
    b.status = "banned"
    db.commit()
    assert client.get(f"/v1/assists/{aid}/verify", headers=auth(c)).status_code == 404
    assert client.get(f"/v1/assists/{aid}/verify", headers=auth(a)).status_code == 200
