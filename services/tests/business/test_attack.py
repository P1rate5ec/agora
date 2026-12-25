"""Attacks by an organisation that tries every route to learn about members, and by people who left a team."""
import itertools

import pytest

from agora.modules.notifications.models import NotificationItem
from tests.business.helpers import intro, join_by_link, later, make_org, opt_in, post_brief, set_plan
from tests.conftest import auth


@pytest.fixture
def paid(client, make_user):
    owner, admin = make_user("Owner"), make_user("Admin")
    make_org(client, owner)
    set_plan(client, admin, "fold-labs", "business")
    return owner, admin


def _received(client, user):
    return client.get("/v1/business/me", headers=auth(user)).json()["intros"]


def _org_sees(client, owner):
    """Everything the organisation can read about its requests, without ids and times."""
    sent = client.get("/v1/business/orgs/fold-labs/intros", headers=auth(owner)).json()
    usage = client.get("/v1/business/orgs/fold-labs/usage", headers=auth(owner)).json()
    return [(x["status"], x["to"], x["category"]) for x in sent], usage["intros_used"]


def _block(client, by, whom):
    assert client.post(f"/v1/moderation/blocks/{whom.id}", headers=auth(by)).status_code < 300


CHANGES = {
    "nothing": lambda c, m, o: None,
    "mute": lambda c, m, o: c.post("/v1/business/me/muted", json={"slug": "fold-labs"}, headers=auth(m)),
    "stop_all": lambda c, m, o: c.post("/v1/business/me/stop-all", headers=auth(m)),
    "other_category": lambda c, m, o: opt_in(c, m, ["hiring"]),
    "block": lambda c, m, o: _block(c, m, o),
    "decline": lambda c, m, o: c.post(f"/v1/business/intros/{_received(c, m)[0]['id']}/answer", json={"accept": False}, headers=auth(m)),
}


def test_after_first_contact_no_change_of_mind_is_visible(client, make_user, paid):
    owner, _ = paid
    views = set()
    for name, change in CHANGES.items():
        member = make_user(name)
        opt_in(client, member)
        assert intro(client, owner, user_id=member.id).status_code == 201
        before = len(_received(client, member))
        change(client, member, owner)
        r = intro(client, owner, user_id=member.id)
        views.add((r.status_code, r.json().get("status"), tuple(sorted(r.json()))))
        assert len(_received(client, member)) == before, name  # never delivered
    assert len(views) == 1, views
    rows, used = _org_sees(client, owner)
    assert set(rows) == {("sent", None, "beta_testing")} and used == 2 * len(CHANGES)


@pytest.mark.parametrize("change", ["mute", "block"])
def test_muting_or_blocking_first_looks_sent_too(client, make_user, paid, change):
    owner, _ = paid
    member = make_user("m")
    opt_in(client, member)
    CHANGES[change](client, member, owner)
    assert intro(client, owner, user_id=member.id).status_code == 201
    assert _received(client, member) == []


def test_pen_name_cannot_be_fingerprinted_by_its_categories(client, make_user, paid):
    """Following up on a hand never says which categories that pen name takes requests for."""
    owner, _ = paid
    a, b = make_user("a"), make_user("b")
    opt_in(client, a, ["hiring", "pilot"])
    bid = post_brief(client, owner)
    for m in (a, b):
        client.post(f"/v1/business/briefs/{bid}/hands", json={}, headers=auth(m))
    hands = client.get("/v1/business/orgs/fold-labs/hands", headers=auth(owner)).json()
    codes = {intro(client, owner, hand_id=h["id"], category=c).status_code
             for h, c in itertools.product(hands, ["consulting", "pilot", "hiring", "advisory"])}
    assert codes == {201}
    assert [i["category"] for i in _received(client, a)] == ["pilot"] and _received(client, b) == []


def test_hidden_hands_leave_no_count_and_no_notification(client, db, make_user, paid):
    owner, _ = paid
    teammate, member = make_user("t"), make_user("m")
    join_by_link(client, owner, teammate)
    _block(client, member, teammate)
    bid = post_brief(client, owner)
    client.post(f"/v1/business/briefs/{bid}/hands", json={}, headers=auth(member))

    def waiting(u):
        return (client.get("/v1/business/orgs/fold-labs/briefs", headers=auth(u)).json()[0]["pending_hands"],
                len(client.get("/v1/business/orgs/fold-labs/hands", headers=auth(u)).json()),
                db.query(NotificationItem).filter_by(user_id=u.id, kind="business.hand_received").count())
    assert waiting(owner) == (1, 1, 1) and waiting(teammate) == (0, 0, 0)


@pytest.mark.parametrize("how", ["removed", "demoted", "left"])
def test_a_former_admin_cannot_return_by_a_link_kept_aside(client, make_user, paid, how):
    owner, _ = paid
    rogue = make_user("rogue")
    seat = join_by_link(client, owner, rogue, role="admin")
    code = client.post("/v1/business/orgs/fold-labs/invite-links", json={"role": "member"}, headers=auth(rogue)).json()["code"]
    if how == "removed":
        client.delete(f"/v1/business/orgs/fold-labs/seats/{seat}", headers=auth(owner))
    elif how == "demoted":
        client.patch(f"/v1/business/orgs/fold-labs/seats/{seat}", json={"role": "member"}, headers=auth(owner))
    else:
        client.post(f"/v1/business/seats/{seat}/answer", json={"accept": False}, headers=auth(rogue))
    assert client.post("/v1/business/invites/redeem", json={"code": code}, headers=auth(make_user("friend"))).status_code == 404


def test_an_old_link_does_not_exceed_a_smaller_plan(client, db, make_user, paid):
    from agora.modules.business.models import BusinessOrg
    owner, _ = paid
    links = [client.post("/v1/business/orgs/fold-labs/invite-links", json={"role": "member"}, headers=auth(owner)).json()["code"]
             for _ in range(3)]
    org = db.query(BusinessOrg).one()
    org.plan_until = later(-1)  # the paid plan ended: two seats
    db.commit()
    codes = [client.post("/v1/business/invites/redeem", json={"code": c}, headers=auth(make_user(f"u{i}"))).status_code
             for i, c in enumerate(links)]
    assert codes == [200, 409, 409]


def test_no_organisation_route_ever_contains_a_member(client, make_user, paid):
    """Every GET a seat holder has, after members acted in every way: never a member id or real name."""
    owner, _ = paid
    members = [make_user(f"Realname{i}") for i in range(3)]
    bid = post_brief(client, owner)
    for m in members:
        opt_in(client, m)
        client.post(f"/v1/business/briefs/{bid}/hands", json={"note": "hello"}, headers=auth(m))
        intro(client, owner, user_id=m.id)
    client.post(f"/v1/business/intros/{_received(client, members[0])[0]['id']}/answer", json={"accept": True}, headers=auth(members[0]))
    for path in ("", "/seats", "/briefs", "/hands", "/intros", "/usage"):
        text = client.get(f"/v1/business/orgs/fold-labs{path}", headers=auth(owner)).text
        assert "Realname" not in text and not any(m.id in text for m in members), path
