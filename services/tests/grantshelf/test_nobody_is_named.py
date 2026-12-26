"""Neither side can find out who the other is by blocking, disconnecting or watching what changes."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core.ids import utcnow
from agora.modules.grantshelf import api, loans, service
from agora.modules.grantshelf.models import GrantLoan
from agora.modules.notifications.models import NotificationItem
from agora.modules.profile.models import Profile
from agora.modules.vault import protocol as proto
from tests.conftest import auth

from .test_lending_rules import APP, World, _on, w  # noqa: F401


def _block(w, who, whom, on=True):  # noqa: F811
    r = getattr(w.client, "post" if on else "delete")(f"/v1/moderation/blocks/{whom.id}", headers=auth(who))
    assert r.status_code < 300, r.text


def _told(w, user) -> int:  # noqa: F811
    return w.db.query(NotificationItem).filter(NotificationItem.user_id == user.id, NotificationItem.kind.like("grantshelf%")).count()


@pytest.mark.parametrize("stage", ["search", "requested", "active"])
def test_what_either_side_sees_does_not_move_with_a_block(w, stage):  # noqa: F811
    lid = {"search": lambda: None, "requested": lambda: w.ask()["id"], "active": w.lend}[stage]()

    def seen():
        return [w.call("get", "/search", w.borrower), w.call("get", "/loans/mine", w.borrower),
                [{k: v for k, v in x.items() if k not in ("views", "last_viewed_at")} for x in w.call("get", "/loans/incoming", w.lender)]]

    before = seen()
    assert before[0]
    for a, b in ((w.borrower, w.lender), (w.lender, w.borrower)):
        _block(w, a, b)
        assert seen() == before
        if stage == "active":
            w.read(lid)
            assert {x["action"] for x in w.call("get", f"/loans/{lid}/access-log", w.lender)} == {"view"}
        if stage == "requested":
            w.call("get", f"/loans/{lid}/borrower-key", w.lender)
        _block(w, a, b, False)
        assert seen() == before
    if stage == "requested":  # and answering works as if nothing had happened
        _block(w, w.lender, w.borrower)
        w.approve(lid)
        assert w.call("get", "/loans/mine", w.borrower)[0]["state"] == "active"


def test_a_request_from_somebody_the_lender_blocked_is_held_for_good(w):  # noqa: F811
    _block(w, w.lender, w.borrower)
    told = _told(w, w.lender)
    mine = w.ask()
    assert mine["state"] == "requested" and set(mine) == set(w.call("get", "/loans/mine", w.borrower)[0]) and "held" not in str(mine)
    for on in (True, False):  # unblocking does not bring it out either
        _block(w, w.lender, w.borrower, on)
        assert w.call("get", "/loans/incoming", w.lender) == [] and _told(w, w.lender) == told
        assert api.export_user_data(w.db, w.lender.id)["loans"] == []
    for path in ("/borrower-key", "/access-log"):
        w.call("get", f"/loans/{mine['id']}{path}", w.lender, status=404)
    w.approve(mine["id"], 404)
    w.call("post", f"/loans/{mine['id']}/decline", w.lender, status=404)
    w.ask(status=409)  # the same answer as for any waiting request
    before = _told(w, w.borrower)
    w.call("delete", f"/applications/{w.app}", w.lender)
    assert w.call("get", "/loans/mine", w.borrower)[0]["state"] == "revoked" and _told(w, w.borrower) == before + 1


def test_a_borrower_who_blocks_the_right_lender_can_still_ask(w):  # noqa: F811
    _block(w, w.borrower, w.lender)
    w.approve(w.ask()["id"])


def test_the_borrowers_details_do_not_vanish_when_the_lender_blocks(w):  # noqa: F811
    prof = w.db.query(Profile).filter_by(user_id=w.borrower.id).one()
    prof.visibility = {"fields": "public", "career_stage": "public"}
    w.db.commit()
    w.ask()
    card = w.call("get", "/loans/incoming", w.lender)[0]["borrower"]
    assert card["fields"] == ["biology"]
    _block(w, w.lender, w.borrower)
    assert w.call("get", "/loans/incoming", w.lender)[0]["borrower"] == card


def test_a_running_loan_does_not_depend_on_the_connection(w, monkeypatch):  # noqa: F811
    from agora.modules.requests import api as rq

    w.call("patch", f"/applications/{w.app}", w.lender, {"audience": {"scope": "connections"}})
    monkeypatch.setattr(rq, "are_connected", lambda *a: True)
    lid = w.ask()["id"]
    monkeypatch.setattr(rq, "are_connected", lambda *a: False)
    w.approve(lid)
    w.call("post", f"/loans/{lid}/accept-terms", w.borrower)
    w.read(lid)


def test_keys_of_loans_that_ran_out_are_forgotten(w, monkeypatch):  # noqa: F811
    lid = w.lend()
    assert loans.forget_expired_keys(w.db) == 0
    w.db.get(GrantLoan, lid).expires_at = utcnow() - timedelta(minutes=1)
    w.db.commit()
    mine = [x for x in api.export_user_data(w.db, w.borrower.id)["loans"] if x["id"] == lid]
    assert mine[0]["state"] == "expired" and mine[0]["wrapped_key"] is None  # even before the job ran
    monkeypatch.setenv("AGORA_FLAG_GRANTSHELF", "0")  # it only erases: also while the feature is off
    assert loans.forget_expired_keys(w.db) == 1 and loans.forget_expired_keys(w.db) == 0
    w.db.commit()
    w.db.expire_all()
    monkeypatch.setenv("AGORA_FLAG_GRANTSHELF", "1")
    assert w.db.get(GrantLoan, lid).wrapped_key is None
    assert w.call("get", "/loans/mine", w.borrower)[0]["state"] == "expired"


def test_a_shelf_has_a_size(w, monkeypatch):  # noqa: F811
    body, _ = proto.encrypt_entry(b"x" * 2000, w.lpub)
    body.pop("kind", None)
    body["redaction_confirmed"] = True
    monkeypatch.setattr(service, "MAX_SHELF_B64", 4000)
    put = lambda part, status=200: w.call("put", f"/applications/{w.app}/docs/{part}", w.lender, body, status)
    put("full_text")
    assert "no room" in put("reviewer_summary", 422)["detail"]
    put("full_text")  # replacing a part does not count it twice
    other = w.call("post", "/applications", w.lender, APP, 201)["id"]
    w.call("put", f"/applications/{other}/docs/full_text", w.lender, body, 422)  # over the whole shelf


def test_what_others_may_not_see_does_not_use_up_the_search(w, monkeypatch):  # noqa: F811
    monkeypatch.setattr(service, "SEARCH_STEP", 2)
    for _ in range(5):
        aid = w.call("post", "/applications", w.lender, {**APP, "year": 2024, "audience": {"scope": "career_stage", "career_stages": ["pi"]}}, 201)["id"]
        body, _k = proto.encrypt_entry(b"x", w.lpub)
        body.pop("kind", None)
        w.call("put", f"/applications/{aid}/docs/full_text", w.lender, {**body, "redaction_confirmed": True})
    assert [a["id"] for a in w.call("get", "/search", w.borrower)] == [w.app]
