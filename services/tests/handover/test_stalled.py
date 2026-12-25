import pytest
from sqlalchemy import select

from agora.core import groups as cg
from agora.core.release_gate import FeatureUnavailable
from agora.modules.handover.models import HandoverAgreement, HandoverMatch
from tests.conftest import auth

from .helpers import (
    BASE,
    accept,
    group_projects,
    interest,
    lab,
    matching_returns,
    offers,
    project,
    terms,
)


@pytest.fixture
def setup(client, db, make_user, monkeypatch):
    admin, member, gid = lab(db, make_user)
    helper, other = make_user("Hal"), make_user("Oona")
    matching_returns(monkeypatch, helper, other)
    pid = project(client, admin, gid).json()["id"]
    client.post(f"{BASE}/stalled/{pid}/match", headers=auth(admin))
    mine, theirs = offers(client, helper)[0]["id"], offers(client, other)[0]["id"]
    return {"admin": admin, "member": member, "gid": gid, "helper": helper, "other": other, "pid": pid,
            "mid": mine, "other_mid": theirs}


def _to_terms(client, s):
    interest(client, s["helper"], s["mid"])
    assert terms(client, s["admin"], s["pid"], s["mid"]).status_code == 200
    return offers(client, s["helper"])[0]


def test_listing_needs_the_rights_confirmation_and_clean_text(client, db, make_user, monkeypatch):
    from agora.modules.moderation import api as moderation

    admin, _, gid = lab(db, make_user)
    assert project(client, admin, gid, rights_confirmed=False).status_code == 400
    monkeypatch.setattr(moderation, "check_text", lambda text: (False, ["x"]))
    assert project(client, admin, gid).status_code == 400
    assert group_projects(client, admin, gid) == []


def test_accepting_works_with_the_ledger_off_and_is_recorded_here(client, db, setup, monkeypatch):
    from agora.modules.ledger import api as ledger

    def off(*a, **k):
        raise FeatureUnavailable("ledger")

    monkeypatch.setattr(ledger, "log_contribution", off)
    offer = _to_terms(client, setup)
    assert offer["terms"] == "Middle author" and "title" not in offer
    r = accept(client, setup["helper"], setup["mid"], version=offer["terms_version"])
    assert r.status_code == 200, r.text
    assert r.json()["title"] == "Secret screen" and r.json()["contact"]["display_name"] == "Ada"
    row = db.scalars(select(HandoverAgreement)).one()
    assert (row.finisher_id, row.terms, row.ledger_entry_id) == (setup["helper"].id, "Middle author", None)


def test_only_one_person_reaches_agreement(client, db, setup):
    _to_terms(client, setup)
    interest(client, setup["other"], setup["other_mid"])
    terms(client, setup["admin"], setup["pid"], setup["other_mid"])
    assert accept(client, setup["helper"], setup["mid"]).status_code == 200
    assert accept(client, setup["other"], setup["other_mid"]).status_code == 409
    assert offers(client, setup["other"])[0]["status"] == "closed"
    p = group_projects(client, setup["admin"], setup["gid"])[0]
    assert p["status"] == "agreed" and [m["name"] for m in p["matches"]] == ["Hal"]


def test_changed_terms_cannot_be_accepted_unread_and_can_be_declined(client, setup):
    offer = _to_terms(client, setup)
    terms(client, setup["admin"], setup["pid"], setup["mid"], "Acknowledgement only")
    assert accept(client, setup["helper"], setup["mid"], version=offer["terms_version"]).status_code == 409
    r = accept(client, setup["helper"], setup["mid"], yes=False)
    assert r.json()["status"] == "interested" and r.json()["terms"] is None


def test_only_the_lister_or_an_admin_offers_terms_or_closes(client, setup):
    interest(client, setup["helper"], setup["mid"])
    assert terms(client, setup["member"], setup["pid"], setup["mid"]).status_code == 403
    assert client.post(f"{BASE}/stalled/{setup['pid']}/close", headers=auth(setup["member"])).status_code == 403
    r = client.post(f"{BASE}/stalled/{setup['pid']}/close", headers=auth(setup["admin"]))
    assert r.json()["status"] == "closed"
    assert {offers(client, setup["helper"])[0]["status"], offers(client, setup["other"])[0]["status"]} == {"closed"}
    assert interest(client, setup["other"], setup["other_mid"]).status_code == 409
    r = client.post(f"{BASE}/stalled/{setup['pid']}/reopen", headers=auth(setup["admin"]))
    assert r.json()["status"] == "open"


def test_stepping_back_and_being_declined(client, setup):
    interest(client, setup["helper"], setup["mid"])
    assert interest(client, setup["helper"], setup["mid"], yes=False).json()["status"] == "declined"
    assert group_projects(client, setup["admin"], setup["gid"])[0]["matches"] == []
    interest(client, setup["other"], setup["other_mid"])
    r = client.post(f"{BASE}/stalled/{setup['pid']}/matches/{setup['other_mid']}/decline",
                    headers=auth(setup["admin"]))
    assert r.status_code == 200 and offers(client, setup["other"])[0]["status"] == "closed"


def test_a_block_says_nothing_and_keeps_the_two_apart(client, db, setup):
    assert client.post(f"/v1/moderation/blocks/{setup['member'].id}", headers=auth(setup["helper"])).status_code == 201
    r = interest(client, setup["helper"], setup["mid"])
    assert r.status_code == 200 and r.json()["status"] == "interested"
    assert group_projects(client, setup["admin"], setup["gid"])[0]["matches"] == []
    assert terms(client, setup["admin"], setup["pid"], setup["mid"]).status_code == 404


def test_a_block_after_terms_closes_the_offer_for_good(client, setup):
    _to_terms(client, setup)
    assert client.post(f"/v1/moderation/blocks/{setup['member'].id}", headers=auth(setup["helper"])).status_code == 201
    r = accept(client, setup["helper"], setup["mid"])
    assert r.json()["status"] == "closed" and "title" not in r.json()


def test_terms_from_someone_who_left_are_not_binding(client, db, setup):
    interest(client, setup["helper"], setup["mid"])
    cg.membership(db, setup["gid"], setup["member"].id).role = "admin"
    db.commit()
    terms(client, setup["member"], setup["pid"], setup["mid"])
    cg.remove_member(db, setup["gid"], setup["member"].id)
    db.commit()
    r = accept(client, setup["helper"], setup["mid"])
    assert r.json()["status"] == "interested" and "no longer" in r.json()["notice"]


def test_matching_is_limited(client, db, make_user, monkeypatch):
    admin, _, gid = lab(db, make_user)
    matching_returns(monkeypatch, *[make_user(f"p{i}") for i in range(40)])
    pid = project(client, admin, gid).json()["id"]
    codes, total = [], 0
    for _ in range(6):
        r = client.post(f"{BASE}/stalled/{pid}/match", headers=auth(admin))
        codes.append(r.status_code)
        total += r.json().get("new_offers", 0) if r.status_code == 200 else 0
    assert total == 15 and codes[-1] == 409


def test_board_shows_only_the_teaser_and_lets_someone_offer(client, db, make_user):
    admin, member, gid = lab(db, make_user)
    helper = make_user("Hal")
    project(client, admin, gid)  # not on the board
    pid = project(client, admin, gid, on_board=True).json()["id"]
    assert client.get(f"{BASE}/board", headers=auth(member)).json() == []  # own group
    listing = client.get(f"{BASE}/board", headers=auth(helper)).json()
    assert [x["id"] for x in listing] == [pid]
    assert set(listing[0]) == {"id", "teaser", "skills", "credit_offered", "my_status"}
    r = client.post(f"{BASE}/board/{pid}/offer", headers=auth(helper))
    assert r.json()["status"] == "interested" and "title" not in r.json()
    assert client.post(f"{BASE}/board/{pid}/offer", headers=auth(helper)).status_code == 409
    assert group_projects(client, admin, gid)[0]["matches"] or group_projects(client, admin, gid)[1]["matches"]


def test_account_deletion_removes_offers_and_unnames_agreements(client, db, setup):
    from agora.core import events

    _to_terms(client, setup)
    accept(client, setup["helper"], setup["mid"])
    events.publish(db, "user.deleted", {"user_id": setup["helper"].id})
    db.commit()
    assert setup["helper"].id not in [m.user_id for m in db.scalars(select(HandoverMatch))]
    row = db.scalars(select(HandoverAgreement)).one()
    db.refresh(row)
    assert row.finisher_id == ""
