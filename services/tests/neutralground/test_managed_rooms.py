"""Rooms opened by another module (Score): members follow and wipe them here, everything else goes through that module."""
import pytest
from sqlalchemy import select

from agora.modules.neutralground import api, service
from agora.modules.notifications.models import NotificationItem
from tests.neutralground.support import Http, sha, two_groups


@pytest.fixture
def w(db, make_user):
    return two_groups(db, make_user)


@pytest.fixture
def h(client):
    return Http(client)


@pytest.fixture
def sid(db, w):
    s = api.open_session(db, w.ga.id, w.gb.id, w.a.id, "Score: eval")["session_id"]
    api.accept_session(db, s, w.b.id)
    db.commit()
    return s


def test_only_the_opening_module_drives_it(db, w, h, sid):
    x = {"name": "x.csv", "sha256": sha(b"x")}
    api.submit_manifest(db, sid, w.ga.id, w.a.id, [x])
    export = api.request_export(db, sid, w.a.id, "sheet.json", sha(b"s"), "sheet")["export_id"]
    db.commit()
    item = h.get(w.a, f"/sessions/{sid}")["my_manifest"][0]["item_id"]
    tries = [("POST", f"/sessions/{sid}/manifest", {"group_id": w.ga.id, "items": [x]}),
             ("DELETE", f"/sessions/{sid}/manifest/{item}", None),
             ("POST", f"/sessions/{sid}/inputs?group_id={w.ga.id}&name=x.csv", None),
             ("POST", f"/sessions/{sid}/runs", {"program": "print(1)"}),
             ("POST", f"/sessions/{sid}/exports", {"artifact_name": "y", "sha256": sha(b"y")}),
             ("POST", f"/exports/{export}/sign", None), ("POST", f"/exports/{export}/decline", None),
             ("GET", f"/exports/{export}/content", None)]
    for method, path, body in tries:
        r = h.call(method, w.a, path, body)
        assert r.status_code == 409 and "continue there" in r.text, (path, r.text)
        assert h.code(w.out, path, body, method=method) == 404, path  # an outsider learns nothing
    seen = h.get(w.b, f"/sessions/{sid}")
    assert seen["managed"] and seen["decides_for"] is None and seen["waiting_for_me"] == []
    assert api.sign_export(db, export, w.a.id)["status"] == "pending"
    assert api.sign_export(db, export, w.b.id)["status"] == "released"
    db.commit()
    assert h.ok(w.b, f"/sessions/{sid}/wipe")["status"] == "wiped"  # stopping is always possible


def test_accepting_goes_through_the_module(db, w, h):
    s = service.open_session(db, w.ga.id, w.gb.id, w.a.id, "Score", managed=True)
    db.commit()
    assert h.code(w.b, f"/sessions/{s.id}/accept") == 409 and h.code(w.out, f"/sessions/{s.id}/accept") == 404


def test_steps_are_not_announced_twice(db, w, h, sid):
    def kinds():
        return set(db.execute(select(NotificationItem.kind).where(NotificationItem.kind.like("neutralground.%"))).scalars())

    api.request_export(db, sid, w.a.id, "sheet.json", sha(b"s"), "sheet")
    assert not kinds()  # the module that opened it tells them
    own = h.room(w)
    api.request_export(db, own, w.a.id, "sheet.json", sha(b"s"), "sheet")
    assert {"neutralground.proposed", "neutralground.opened", "neutralground.export_requested"} <= kinds()
