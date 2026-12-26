"""Signatures, expiry, wipes that fail, people and groups going away, and a member's own data."""
from datetime import timedelta

import pytest

from agora.core import events
from agora.core.groups import erase_user, remove_member
from agora.core.ids import utcnow
from agora.modules.neutralground import api, provider
from agora.modules.neutralground.models import ExportRequest, GroundSession, ManifestItem
from tests.neutralground.support import Http, make_admin, sha, two_groups


@pytest.fixture
def ground():
    p = provider.FakeGroundProvider(job=lambda i, c: {"sum.txt": b"3"})
    provider.set_provider(p)
    yield p
    provider.set_provider(None)


@pytest.fixture
def w(db, make_user, ground):
    return two_groups(db, make_user)


@pytest.fixture
def h(client):
    return Http(client)


def _export(h, w, sid):
    return h.ok(w.a, f"/sessions/{sid}/exports", {"artifact_name": "paper.pdf", "sha256": sha(b"p")})["export_id"]


def _notices(db, user, kind):
    from agora.modules.notifications.models import NotificationItem

    return db.query(NotificationItem).filter_by(user_id=user.id, kind=f"neutralground.{kind}").count()


# ---- signatures
def test_a_signer_who_is_no_longer_admin_does_not_count(h, w, db):
    sid = h.room(w)
    eid = _export(h, w, sid)
    h.ok(w.a2, f"/exports/{eid}/sign")
    from agora.core.groups import membership

    membership(db, w.ga.id, w.a2.id).role = "member"  # demoted, and the event never came
    db.commit()
    e = h.ok(w.b, f"/exports/{eid}/sign")
    assert e["status"] == "pending" and e["signed_by_groups"] == [w.gb.id]
    assert h.ok(w.a, f"/exports/{eid}/sign")["status"] == "released"


def test_a_signature_lapses_when_the_signer_leaves_and_the_group_is_asked_again(h, w, db):
    sid = h.room(w)
    eid = _export(h, w, sid)
    h.ok(w.a2, f"/exports/{eid}/sign")
    remove_member(db, w.ga.id, w.a2.id)
    db.commit()
    s = h.get(w.a, f"/sessions/{sid}")
    assert s["exports"][0]["signed_by_groups"] == [] and s["waiting_for_me"] == ["sign"]
    assert _notices(db, w.a, "signature_lapsed") == 1 and _notices(db, w.b, "signature_lapsed") == 0


def test_a_released_result_stays_released(h, w, db):
    sid = h.room(w)
    eid = _export(h, w, sid)
    h.ok(w.a2, f"/exports/{eid}/sign")
    h.ok(w.b, f"/exports/{eid}/sign")
    remove_member(db, w.ga.id, w.a2.id)
    db.commit()
    assert api.export_is_released(db, eid)


def test_a_member_of_both_groups_cannot_release_alone(h, w, db):
    sid = h.room(w)
    eid = _export(h, w, sid)
    h.ok(w.a2, f"/exports/{eid}/sign")
    make_admin(db, w.gb.id, w.a2.id)
    db.commit()
    assert h.code(w.a2, f"/exports/{eid}/sign") == 403
    e = h.ok(w.b, f"/exports/{eid}/sign")  # a2 stands in both now, so the first signature fell away
    assert e["status"] == "pending" and e["signed_by_groups"] == [w.gb.id]


def test_declined_exports_are_final(h, w):
    sid = h.room(w)
    eid = _export(h, w, sid)
    h.ok(w.a, f"/exports/{eid}/sign")
    assert h.ok(w.b, f"/exports/{eid}/decline")["status"] == "declined"
    assert h.code(w.b, f"/exports/{eid}/sign") == h.code(w.a, f"/exports/{eid}/sign") == 409
    assert h.code(w.a, f"/exports/{eid}/content", method="GET") == 409


# ---- files
def test_files_can_be_replaced_and_removed(h, w, ground):
    sid = h.room(w)
    h.bring(w.a, w.ga, sid, "x.csv", b"1")
    h.bring(w.a, w.ga, sid, "x.csv", b"2")
    v = h.get(w.a, f"/sessions/{sid}")
    assert [(i["name"], i["sha256"], i["in_room"], i["size"]) for i in v["my_manifest"]] == [("x.csv", sha(b"2"), True, 1)]
    g = next(iter(ground.grounds.values()))
    assert g["inputs"] == {"a/x.csv": b"2"}
    v = h.ok(w.am, f"/sessions/{sid}/manifest/{v['my_manifest'][0]['item_id']}", method="DELETE")
    assert v["my_manifest"] == [] and g["inputs"] == {}


@pytest.mark.parametrize("name", ["../x", "/etc/passwd", "a b.csv", "a/../b", "x\n", "é.csv", "."])
def test_unusable_names_are_refused_when_listed(h, w, name):
    sid = h.room(w)
    body = {"group_id": w.ga.id, "items": [{"name": name, "sha256": "a" * 64}]}
    assert h.code(w.a, f"/sessions/{sid}/manifest", body) == (200 if name == "x\n" else 400)  # outer space is trimmed


def test_a_group_has_a_quota_per_room(h, w, monkeypatch):
    from agora.modules.neutralground import files

    monkeypatch.setattr(files, "MAX_GROUP_MB", 1)
    sid = h.room(w)
    big = b"x" * 700_000
    h.bring(w.a, w.ga, sid, "one", big)
    h.bring(w.b, w.gb, sid, "one", big)  # the other group's files do not count
    h.ok(w.a, f"/sessions/{sid}/manifest", {"group_id": w.ga.id, "items": [{"name": "two", "sha256": sha(big)}]})
    assert h.code(w.a, f"/sessions/{sid}/inputs", params={"group_id": w.ga.id, "name": "two"}, content=big) == 400


def test_an_upload_without_a_length_is_cut_off_at_the_limit():
    import asyncio

    from fastapi import HTTPException

    from agora.modules.neutralground.router import _body

    read = []

    class Request:
        async def stream(self):
            for _ in range(100):
                read.append(1)
                yield b"x" * 100

    assert len(asyncio.run(_body(Request(), 10_000))) == 10_000
    read.clear()
    with pytest.raises(HTTPException):
        asyncio.run(_body(Request(), 250))
    assert len(read) == 3


def test_the_screen_is_told_the_real_upload_limit(h, w):
    from agora.core.config import get_settings

    sid = h.room(w)
    limit = h.get(w.a, f"/sessions/{sid}")["limits"]["max_file_bytes"]
    data = b"x" * limit
    if limit <= get_settings().max_body_bytes:  # no larger allowance for this route in core/http.py
        h.bring(w.a, w.ga, sid, "fits", data)
        h.ok(w.a, f"/sessions/{sid}/manifest", {"group_id": w.ga.id, "items": [{"name": "over", "sha256": "a" * 64}]})
        r = h.call("POST", w.a, f"/sessions/{sid}/inputs", params={"group_id": w.ga.id, "name": "over"}, content=data + b"x")
        assert r.status_code == 413


def test_provider_errors_do_not_show_server_paths(h, w, ground):
    sid = h.room(w)

    def broken(*a):
        raise OSError("/srv/secret/path: no space left")

    ground.stage = broken
    h.ok(w.a, f"/sessions/{sid}/manifest", {"group_id": w.ga.id, "items": [{"name": "x", "sha256": sha(b"1")}]})
    r = h.call("POST", w.a, f"/sessions/{sid}/inputs", params={"group_id": w.ga.id, "name": "x"}, content=b"1")
    assert r.status_code == 400 and "/srv" not in r.text


# ---- expiry and wipe
def _expire(db, sid):
    db.get(GroundSession, sid).expires_at = utcnow() - timedelta(minutes=1)
    db.commit()


def test_an_expired_room_is_closed_before_the_job_runs(h, w, db):
    sid = h.room(w)
    eid = _export(h, w, sid)
    _expire(db, sid)
    assert h.get(w.a, "/sessions")[0]["status"] == "wiping"
    assert h.code(w.a, f"/exports/{eid}/sign") == h.code(w.a, f"/sessions/{sid}/runs", {"program": "p"}) == 409
    assert db.get(GroundSession, sid).status == "open"  # a refusal rolls back, so it must not have wiped
    assert api.expire_due(db) == 1
    db.commit()
    s = h.get(w.a, f"/sessions/{sid}")
    assert s["status"] == "wiped" and s["wipe_reason"] == "expired" and s["wipe_seal_id"]
    assert s["exports"][0]["status"] == "voided"


def test_a_wipe_that_fails_closes_the_room_and_is_retried(h, w, db, ground):
    sid, other = h.room(w), h.room(w)
    works = ground.destroy
    first = db.get(GroundSession, sid).provider_ref

    def destroy(ref):
        if ref == first:
            raise RuntimeError("docker is down")
        return works(ref)

    ground.destroy = destroy
    s = h.ok(w.a, f"/sessions/{sid}/wipe")
    assert s["status"] == "wiping" and s["wiped_at"] is None and s["wipe_seal_id"] is None
    assert h.code(w.a, f"/sessions/{sid}/runs", {"program": "p"}) == 409
    _expire(db, other)
    assert api.expire_due(db) == 1  # the stuck room does not keep the other one alive
    db.commit()
    ground.destroy = works
    assert api.expire_due(db) == 1
    db.commit()
    s = h.get(w.a, f"/sessions/{sid}")
    assert s["status"] == "wiped" and s["wipe_reason"] == "requested"
    acts = [a["action"] for a in h.get(w.a, f"/sessions/{sid}/audit")]
    assert acts.count("wipe_failed") == 1 and acts.count("wiped") == 1


def test_a_switched_provider_never_claims_a_wipe(h, w, db):
    sid = h.room(w)
    db.get(GroundSession, sid).provider = "container"
    db.commit()
    assert h.ok(w.a, f"/sessions/{sid}/wipe")["status"] == "wiping"


def test_warning_and_unanswered_proposals(h, w, db):
    sid = h.room(w)
    old = h.ok(w.a, "/sessions", {"group_a_id": w.ga.id, "group_b_id": w.gb.id})["session_id"]
    db.get(GroundSession, sid).expires_at = utcnow() + timedelta(hours=3)
    db.get(GroundSession, old).created_at = utcnow() - timedelta(days=15)
    db.commit()
    api.expire_due(db)
    api.expire_due(db)
    db.commit()
    assert _notices(db, w.a, "expiring") == _notices(db, w.b, "expiring") == 1
    assert h.get(w.a, f"/sessions/{old}")["status"] == "cancelled" and h.get(w.a, f"/sessions/{sid}")["status"] == "open"


def test_a_failed_start_can_be_tried_again(h, w, ground):
    ground.fail_provision = True
    sid = h.ok(w.a, "/sessions", {"group_a_id": w.ga.id, "group_b_id": w.gb.id})["session_id"]
    assert h.ok(w.b, f"/sessions/{sid}/accept")["status"] == "failed"
    ground.fail_provision = False
    assert h.code(w.a, f"/sessions/{sid}/accept") == 403
    assert h.ok(w.b, f"/sessions/{sid}/accept")["status"] == "open"
    assert h.code(w.b, f"/sessions/{sid}/accept") == 409


# ---- people and groups going away
def test_a_closed_or_empty_group_ends_its_rooms(h, w, db, ground):
    sid = h.room(w)
    waiting = h.ok(w.b, "/sessions", {"group_a_id": w.gb.id, "group_b_id": w.ga.id})["session_id"]
    for u in (w.a, w.a2, w.am):
        remove_member(db, w.ga.id, u.id)
    db.commit()
    s = h.get(w.b, f"/sessions/{sid}")
    assert s["status"] == "wiped" and s["wipe_reason"] == "group_closed"
    assert not any(g["alive"] for g in ground.grounds.values())
    assert h.get(w.b, f"/sessions/{waiting}")["status"] == "cancelled"
    sid = _second_room(h, w, db)
    events.publish(db, "group.archived", {"group_id": w.gb.id})
    db.commit()
    assert db.get(GroundSession, sid, populate_existing=True).status == "wiped"


def _second_room(h, w, db):
    from agora.core.groups import create_group

    w.ga = create_group(db, "Lab C", w.a.id)
    db.commit()
    return h.room(w)


def test_account_deletion_and_export(h, w, db):
    sid = h.room(w)
    h.bring(w.a2, w.ga, sid, "x.csv", b"1")
    h.bring(w.b, w.gb, sid, "their.csv", b"2")
    eid, signed = _export(h, w, sid), _export(h, w, sid)
    h.ok(w.a2, f"/exports/{eid}/sign")
    h.ok(w.a2, f"/exports/{signed}/sign")
    h.ok(w.b, f"/exports/{signed}/sign")
    mine = api.export_user_data(db, w.a2.id)
    assert [f["name"] for f in mine["files_listed"]] == ["x.csv"] and "their.csv" not in str(mine)
    assert {a["action"] for a in mine["actions"]} >= {"manifest", "input_staged", "export_signed"}
    opener = api.export_user_data(db, w.a.id)
    assert opener["sessions"][0]["opened"] and len(opener["export_requests"]) == 2
    events.publish(db, "user.deleted", {"user_id": w.a2.id})
    erase_user(db, w.a2.id)
    db.commit()
    assert db.query(ManifestItem).filter_by(name="x.csv").one().user_id == "deleted"
    assert db.get(ExportRequest, eid).signatures == {}
    assert db.get(ExportRequest, signed).signatures[w.ga.id]["user_id"] == "deleted"
    text = str(h.get(w.a, f"/sessions/{sid}")) + str(h.get(w.a, f"/sessions/{sid}/audit"))
    assert w.a2.id not in text and api.export_user_data(db, w.a2.id)["actions"] == []
    assert api.export_is_released(db, signed)


def test_works_without_the_seal_module(h, w, monkeypatch):
    from agora.core.release_gate import FeatureUnavailable
    from agora.modules.seal import api as seal_api

    def off(*a, **k):
        raise FeatureUnavailable("seal")

    monkeypatch.setattr(seal_api, "seal_hash", off)
    monkeypatch.setattr(seal_api, "seal_payload", off)
    sid = h.room(w)
    h.bring(w.a, w.ga, sid, "x.csv", b"1")
    assert h.get(w.a, f"/sessions/{sid}")["my_manifest"][0]["seal_id"] is None
    assert h.ok(w.a, f"/sessions/{sid}/wipe")["status"] == "wiped"


def test_audit_is_paged(h, w):
    sid = h.room(w)
    first = h.get(w.a, f"/sessions/{sid}/audit?limit=2")
    assert [a["action"] for a in first] == ["proposed", "accepted"]
    assert h.get(w.a, f"/sessions/{sid}/audit?limit=1&newest_first=true")[0]["action"] == "provisioned"
