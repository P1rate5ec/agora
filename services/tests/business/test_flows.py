"""Organisation lifecycle: edit, team, ownership, briefs, hands, plans, staff queue, deletion and export."""
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from agora.core import release
from agora.core.events import publish
from agora.modules.business import api, billing
from agora.modules.business.models import BusinessOrg
from tests.business.helpers import BRIEF, intro, join_by_link, later, make_org, opt_in, post_brief, set_plan
from tests.conftest import auth


def _org(client, owner, slug="fold-labs"):
    return client.get(f"/v1/business/orgs/{slug}", headers=auth(owner)).json()


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x", "http://user:pw@example.org",
                                 "http://127.0.0.1/", "http://localhost", "https://exa mple.org", "ftp://example.org",
                                 "https://еxample.org", "https://example.org\\@evil.test"])
def test_unsafe_website_refused(client, make_user, url):
    r = client.post("/v1/business/orgs", json={"name": "Fold Labs", "website": url}, headers=auth(make_user()))
    assert r.status_code == 400, url


def test_website_gets_https(client, make_user):
    u = make_user()
    assert make_org(client, u, website="example.org/about")["website"] == "https://example.org/about"


def test_lookalike_and_reserved_names(client, make_user):
    a, b = make_user("a"), make_user("b")
    make_org(client, a, name="Fold Labs")
    for name in ("FOLD  LABS", "Fold-Labs Inc.", "F0ld Labs", "Fоld Labs", "Agora Staff", "Ag0ra", "bad\u202ename"):
        r = client.post("/v1/business/orgs", json={"name": name}, headers=auth(b))
        assert r.status_code in (400, 409), name
    assert make_org(client, b, name="Fold Laboratories")


def test_rename_or_new_website_loses_verification(client, make_user):
    owner, mod, admin = make_user("o"), make_user("mod"), make_user("admin")
    make_org(client, owner, kind="business", name="Acme Research")
    set_plan(client, admin, "acme-research", "business")
    client.post("/v1/business/admin/orgs/acme-research/status", json={"verified": True}, headers=auth(mod, "moderator"))
    assert _org(client, owner, "acme-research")["verified"] is True
    r = client.patch("/v1/business/orgs/acme-research", json={"tagline": "New line"}, headers=auth(owner))
    assert r.json()["verified"] is True
    r = client.patch("/v1/business/orgs/acme-research", json={"name": "Famous University"}, headers=auth(owner))
    assert r.json()["verified"] is False and r.json()["name"] == "Famous University"


def test_team_roles_transfer_and_leaving(client, make_user):
    owner, admin, member, other = make_user("o"), make_user("Ana"), make_user("Ben"), make_user("x")
    make_org(client, owner)
    set_plan(client, make_user("staff"), "fold-labs", "startup_plus")
    admin_seat = join_by_link(client, owner, admin, role="admin")
    member_seat = join_by_link(client, owner, member)
    seats = client.get("/v1/business/orgs/fold-labs/seats", headers=auth(member)).json()
    assert [(s["name"], s["role"]) for s in seats] == [("o", "owner"), ("Ana", "admin"), ("Ben", "member")]
    assert client.get("/v1/business/orgs/fold-labs/seats", headers=auth(other)).status_code == 403
    owner_seat = seats[0]["seat_id"]
    url = "/v1/business/orgs/fold-labs"
    # admins cannot invite admins, remove the owner or change roles
    assert client.post(f"{url}/invite-links", json={"role": "admin"}, headers=auth(admin)).status_code == 403
    assert client.delete(f"{url}/seats/{owner_seat}", headers=auth(admin)).status_code == 400
    assert client.patch(f"{url}/seats/{member_seat}", json={"role": "admin"}, headers=auth(admin)).status_code == 403
    assert client.delete(f"{url}/seats/{admin_seat}", headers=auth(member)).status_code == 403
    assert client.delete(f"{url}/seats/{owner_seat}", headers=auth(owner)).status_code == 400
    assert client.post(f"{url}/transfer", json={"seat_id": member_seat}, headers=auth(admin)).status_code == 403
    assert client.post(f"{url}/transfer", json={"seat_id": member_seat}, headers=auth(owner)).status_code == 200
    assert _org(client, member)["my_role"] == "owner" and _org(client, owner)["my_role"] == "admin"
    assert client.delete(f"{url}/seats/{owner_seat}", headers=auth(owner)).status_code == 204  # leave
    assert _org(client, owner)["my_role"] is None


def test_invite_links_are_single_use_and_expire(client, db, make_user, monkeypatch):
    owner, a, b = make_user("o"), make_user("a"), make_user("b")
    make_org(client, owner)
    code = client.post("/v1/business/orgs/fold-labs/invite-links", json={"role": "member"},
                       headers=auth(owner)).json()["code"]
    peek = client.post("/v1/business/invites/peek", json={"code": code}, headers=auth(a)).json()
    assert peek == {"org": "Fold Labs", "slug": "fold-labs", "role": "member"}
    assert client.post("/v1/business/invites/redeem", json={"code": code}, headers=auth(owner)).status_code == 409
    assert client.post("/v1/business/invites/redeem", json={"code": code}, headers=auth(a)).status_code == 200
    assert client.post("/v1/business/invites/redeem", json={"code": code}, headers=auth(b)).status_code == 404
    set_plan(client, make_user("s"), "fold-labs", "startup_plus")
    code = client.post("/v1/business/orgs/fold-labs/invite-links", json={"role": "member"},
                       headers=auth(owner)).json()["code"]
    monkeypatch.setattr("agora.modules.business.team.utcnow", lambda: later(15))
    assert client.post("/v1/business/invites/redeem", json={"code": code}, headers=auth(b)).status_code == 404


def test_inviting_by_id_only_reaches_connections_and_reads_the_same(client, make_user, monkeypatch):
    owner, stranger = make_user("o"), make_user("s")
    bot = make_user("bot", is_agent=True, owner_user_id=owner.id)
    make_org(client, owner)
    monkeypatch.setattr("agora.modules.requests.api.are_connected", lambda db, a, b: False)
    got = {client.post("/v1/business/orgs/fold-labs/seats", json={"user_id": i}, headers=auth(owner)).text
           for i in (stranger.id, bot.id, "nobody")}
    assert len(got) == 1


def test_brief_lifecycle(client, make_user):
    owner, member = make_user("o"), make_user("m")
    make_org(client, owner)
    bid = post_brief(client, owner)
    h = auth(owner)
    r = client.patch(f"/v1/business/briefs/{bid}", json={"title": "Try the new pipeline"}, headers=h)
    assert r.status_code == 200 and r.json()["title"] == "Try the new pipeline" and r.json()["body"] == BRIEF["body"]
    client.post(f"/v1/business/briefs/{bid}/hands", json={}, headers=auth(member))
    assert client.get("/v1/business/orgs/fold-labs/briefs", headers=h).json()[0]["pending_hands"] == 1
    client.post(f"/v1/business/briefs/{bid}/close", headers=h)
    assert client.get("/v1/business/briefs", headers=auth(member)).json() == []
    second = post_brief(client, owner)
    assert client.post(f"/v1/business/briefs/{bid}/reopen", headers=h).status_code == 409  # free plan: one open
    assert client.delete(f"/v1/business/briefs/{second}", headers=h).status_code == 204
    assert client.post(f"/v1/business/briefs/{bid}/reopen", headers=h).status_code == 200
    assert client.get("/v1/business/briefs", headers=auth(member)).json()[0]["raised"] is True


def test_hand_withdraw_and_raise_again(client, db, make_user):
    owner, member = make_user("o"), make_user("m")
    make_org(client, owner)
    bid = post_brief(client, owner)
    url = f"/v1/business/briefs/{bid}/hands"
    hid = client.post(url, json={"note": "one"}, headers=auth(member)).json()["id"]
    assert client.delete(f"/v1/business/hands/{hid}", headers=auth(member)).status_code == 204
    assert client.get("/v1/business/orgs/fold-labs/hands", headers=auth(owner)).json() == []
    r = client.post(f"/v1/business/hands/{hid}/answer", json={"accept": True}, headers=auth(owner))
    assert r.status_code == 404
    assert client.post(url, json={"note": "two"}, headers=auth(member)).status_code == 201
    assert client.get("/v1/business/orgs/fold-labs/hands", headers=auth(owner)).json()[0]["note"] == "two"


def test_suspended_org_is_frozen_but_its_team_sees_why(client, make_user):
    owner, mod, member = make_user("o"), make_user("mod"), make_user("m")
    make_org(client, owner)
    bid = post_brief(client, owner)
    client.post("/v1/business/admin/orgs/fold-labs/status", json={"status": "suspended"}, headers=auth(mod, "moderator"))
    assert _org(client, owner)["status"] == "suspended"
    assert client.get("/v1/business/orgs/fold-labs", headers=auth(member)).status_code == 404
    assert client.post(f"/v1/business/briefs/{bid}/hands", json={}, headers=auth(member)).status_code == 404
    assert client.patch("/v1/business/orgs/fold-labs", json={"tagline": "x"}, headers=auth(owner)).status_code == 409
    assert client.delete("/v1/business/orgs/fold-labs", headers=auth(owner)).status_code == 409


def test_close_organisation(client, db, make_user):
    owner, admin, member = make_user("o"), make_user("a"), make_user("m")
    make_org(client, owner)
    join_by_link(client, owner, admin, role="admin")
    bid = post_brief(client, owner)
    client.post(f"/v1/business/briefs/{bid}/hands", json={}, headers=auth(member))
    assert client.delete("/v1/business/orgs/fold-labs", headers=auth(admin)).status_code == 403
    assert client.delete("/v1/business/orgs/fold-labs", headers=auth(owner)).status_code == 204
    me = client.get("/v1/business/me", headers=auth(member)).json()
    assert me["hands"] == [] and db.execute(select(BusinessOrg)).first() is None


def test_plan_requests_terms_expiry_and_downgrade(client, db, make_user):
    owner, admin, member = make_user("o"), make_user("staff"), make_user("m")
    make_org(client, owner)
    url = "/v1/business/orgs/fold-labs/plan-requests"
    client.post(url, json={"plan": "business", "cycle": "monthly"}, headers=auth(owner))
    client.post(url, json={"plan": "startup_plus", "cycle": "annual"}, headers=auth(owner))
    reqs = client.get("/v1/business/admin/plan-requests", headers=auth(admin, "admin")).json()
    assert [(r["plan"], r["cycle"]) for r in reqs] == [("startup_plus", "annual")]
    out = set_plan(client, admin, "fold-labs", "startup_plus")
    assert out["cycle"] == "annual" and out["renews_at"][:4] >= "2027"
    plans = {p["id"]: p for p in client.get("/v1/business/plans", headers=auth(owner)).json()["plans"]}
    assert plans["startup_plus"]["annual_price_minor"] == plans["startup_plus"]["price_minor"] * 10
    assert api.plan_of(db, owner.id) == "business" and api.plan_of(db, member.id) == "individual"
    ids = [post_brief(client, owner, title=f"Brief number {i}") for i in range(3)]
    # The term ends: the free limits apply at once, even before the daily job.
    org = db.execute(select(BusinessOrg)).scalar_one()
    org.plan_until = later(-1)
    db.commit()
    db.expire_all()
    assert api.plan_of(db, owner.id) == "individual"
    assert [b["id"] for b in client.get("/v1/business/briefs", headers=auth(member)).json()] == [ids[0]]
    held = client.get("/v1/business/orgs/fold-labs/briefs", headers=auth(owner)).json()
    assert [b["on_hold"] for b in held] == [True, True, False]
    opt_in(client, member)
    assert "paid plan" in intro(client, owner, user_id=member.id).json()["detail"]
    assert billing.lapse_expired(db) == 1
    db.commit()
    assert client.get("/v1/business/orgs/fold-labs/usage", headers=auth(owner)).json()["plan"] == "startup_free"


def test_month_arithmetic_and_reject_and_cancel(client, make_user):
    assert billing.add_months(datetime(2027, 1, 31, tzinfo=UTC), 1).day == 28
    assert billing.add_months(datetime(2028, 2, 29, tzinfo=UTC), 12).isoformat()[:10] == "2029-02-28"
    assert billing.add_months(datetime(2027, 12, 5, tzinfo=UTC), 1).isoformat()[:10] == "2028-01-05"
    owner, admin = make_user("o"), make_user("s")
    make_org(client, owner)
    url = "/v1/business/orgs/fold-labs/plan-requests"
    client.post(url, json={"plan": "business"}, headers=auth(owner))
    assert client.delete(url, headers=auth(owner)).status_code == 204
    assert client.delete(url, headers=auth(owner)).status_code == 404
    rid = client.post(url, json={"plan": "business"}, headers=auth(owner)).json()["id"]
    r = client.post(f"/v1/business/admin/plan-requests/{rid}/reject", json={"reason": "no"}, headers=auth(owner))
    assert r.status_code == 403
    r = client.post(f"/v1/business/admin/plan-requests/{rid}/reject", json={"reason": "no"},
                    headers=auth(admin, "admin"))
    assert r.json()["status"] == "rejected"


def test_report_and_limits(client, make_user):
    owner, member = make_user("o"), make_user("m")
    make_org(client, owner)
    r = client.post("/v1/business/orgs/fold-labs/report", json={"reason": "impersonation", "details": "pretending to be us"}, headers=auth(member))
    assert r.status_code == 201
    assert client.get("/v1/business/directory?limit=1000", headers=auth(member)).status_code == 422
    assert client.get("/v1/business/directory?offset=1", headers=auth(member)).json() == []


def test_owner_deletion_promotes_an_admin_and_export(client, db, make_user):
    owner, admin, member = make_user("o"), make_user("a"), make_user("m")
    make_org(client, owner)
    join_by_link(client, owner, admin, role="admin")
    bid = post_brief(client, owner)
    client.post(f"/v1/business/briefs/{bid}/hands", json={"note": "my note"}, headers=auth(member))
    assert api.export_user_data(db, member.id)["hands"][0]["note"] == "my note"
    assert api.export_user_data(db, owner.id)["briefs_posted"][0]["title"] == BRIEF["title"]
    publish(db, "user.deleted", {"user_id": owner.id})
    db.commit()
    assert _org(client, admin)["my_role"] == "owner"


def test_plan_of_answers_while_the_module_is_off(db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "byoagent")
    release.reload()
    try:
        from agora.modules.byoagent.plans import plan_for
        assert plan_for(db, make_user().id) == "individual"
    finally:
        monkeypatch.undo()
        release.reload()


def test_brief_list_marks_your_own_organisation(client, make_user):
    owner, reader = make_user(), make_user()
    make_org(client, owner)
    admin = make_user()
    set_plan(client, admin, "fold-labs", "startup_plus")
    post_brief(client, owner)
    assert client.get("/v1/business/briefs", headers=auth(owner)).json()[0]["yours"] is True
    assert client.get("/v1/business/briefs", headers=auth(reader)).json()[0]["yours"] is False


def test_turning_a_request_down_does_not_add_paid_time(client, make_user):
    owner, admin = make_user(), make_user()
    make_org(client, owner)
    first = set_plan(client, admin, "fold-labs", "startup_plus")["renews_at"]
    assert set_plan(client, admin, "fold-labs", "startup_plus")["renews_at"] == first
    assert set_plan(client, admin, "fold-labs", "startup_plus", "monthly")["renews_at"] > first
