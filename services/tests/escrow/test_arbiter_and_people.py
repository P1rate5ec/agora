"""Choosing an arbiter fairly, who may see and do what, members who leave, and what the history shows."""
from __future__ import annotations

import pytest

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.groups import add_member, create_group
from agora.modules.escrow import agentspend, api, arbiterdraw, dealcard, service, settlement, terms, views
from agora.modules.escrow.models import EscrowDisputeNote
from tests.conftest import auth
from tests.escrow import flow
from tests.escrow.flow import call, cfg, delivered, funded, signed


@pytest.fixture(autouse=True)
def _defaults():
    cfg()


@pytest.fixture
def two(make_user):
    return make_user(), make_user()


@pytest.fixture
def experts(make_user, monkeypatch):
    pool = [make_user(f"Expert {i}") for i in range(12)]
    from agora.modules.matching import api as matching

    monkeypatch.setattr(matching, "search_people", lambda db, text, exclude_user_ids=(), limit=20: [
        {"user_id": u.id, "score": 1.0, "why": ""} for u in pool if u.id not in exclude_user_ids][:limit])
    return pool


# --- naming --------------------------------------------------------------------------------------------
def test_every_reason_against_a_candidate_reads_the_same(db, make_user, two, monkeypatch):
    a, b = two
    did = signed(db, a, b)
    member, blocked, friend = make_user(), make_user(), make_user()
    add_member(db, create_group(db, "Lab", b.id).id, member.id)
    from agora.modules.moderation import api as moderation
    from agora.modules.requests import api as requests_api

    monkeypatch.setattr(moderation, "is_blocked", lambda db, x, y: blocked.id in (x, y))
    monkeypatch.setattr(requests_api, "are_connected", lambda db, x, y: friend.id in (x, y))
    said = set()
    for uid in (member.id, blocked.id, friend.id, make_user(adult_confirmed=False).id, "user_none",
                make_user(is_agent=True, owner_user_id=make_user().id).id):
        with pytest.raises(BadRequest) as e:
            dealcard.nominate_arbiter(db, did, a.id, uid)
        said.add(str(e.value.detail))
    assert len(said) == 1 and service.get_deal(db, did).state == "accepted"


def test_a_declined_arbiter_can_be_replaced(db, make_user, two):
    a, b = two
    arb, other = make_user(), make_user()
    did = signed(db, a, b, arbiter=arb)
    dealcard.respond_arbiter(db, did, arb.id, False)
    with pytest.raises(NotFound):
        dealcard.viewer_role(db, service.get_deal(db, did), arb.id)
    dealcard.nominate_arbiter(db, did, b.id, other.id)
    dealcard.respond_arbiter(db, did, other.id, True)
    service.sign(db, did, a.id)
    service.sign(db, did, b.id)
    assert service.fund(db, did, a.id)["checkout_url"]


# --- the draw --------------------------------------------------------------------------------------------
def test_the_draw_is_random_and_cannot_be_repeated_until_it_suits(db, two, experts):
    a, b = two
    seen = set()
    for _ in range(8):
        did = signed(db, a, b)
        first = arbiterdraw.propose_candidates(db, did, a.id)
        assert arbiterdraw.propose_candidates(db, did, b.id) == first and len(set(first)) == 3
        seen.add(tuple(sorted(first)))
        service.cancel(db, did, a.id)
    assert len(seen) > 1  # 220 possible draws: eight equal ones do not happen


def test_each_side_strikes_once_and_the_last_one_is_named(db, two, experts):
    a, b = two
    did = signed(db, a, b)
    c = arbiterdraw.propose_candidates(db, did, a.id)
    arbiterdraw.strike(db, did, a.id, c[0])
    with pytest.raises(Conflict):
        arbiterdraw.strike(db, did, a.id, c[1])
    with pytest.raises(BadRequest):
        arbiterdraw.strike(db, did, b.id, c[0])
    arbiterdraw.strike(db, did, b.id, c[2])
    assert service.get_deal(db, did).arbiter_id == c[1]
    assert arbiterdraw.propose_candidates(db, did, a.id) == c  # still the same draw
    dealcard.respond_arbiter(db, did, c[1], False)
    again = arbiterdraw.propose_candidates(db, did, a.id)
    assert not set(again) & set(c)


def test_a_draw_made_for_other_terms_is_void(db, two, experts):
    a, b = two
    did = signed(db, a, b)
    c = arbiterdraw.propose_candidates(db, did, a.id)
    terms.revise(db, did, a.id, {"milestones": [{"amount_minor": 2000}]})
    with pytest.raises(Conflict, match="draw again"):
        arbiterdraw.strike(db, did, b.id, c[0])


# --- who may do what --------------------------------------------------------------------------------------
def test_permissions(client, db, make_user, two):
    a, b = two
    arb, x = make_user(), make_user()
    staff = make_user()
    bot = make_user(is_agent=True, owner_user_id=a.id)
    kid = make_user(adult_confirmed=False)
    did = delivered(db, a, b, arbiter=arb)
    mid = flow.steps(db, did)[0].id
    db.commit()
    d, m = f"/deals/{did}", f"/deals/{did}/milestones/{mid}"
    for path in ("", "/audit", "/receipts", "/card", "/evidence-pack"):
        for who in (a, b, arb):
            call(client, "get", d + path, who)
        # staff read a case through the staff queue, not here; without the age check nothing here answers at all
        for headers, code in ((flow.auth(x), 404), (flow.auth(staff, "moderator"), 404), (flow.auth(kid), 403)):
            assert client.get(flow.B + d + path, headers=headers).status_code == code, path
    hashes = {"statement": "s", "file_hashes": []}
    routes = [(f"{m}/deliver", {}), (f"{m}/approve", {}), (f"{m}/request-changes", {"note": "n"}), (f"{d}/dispute", hashes),
              (f"{d}/dispute/notes", hashes), (f"{d}/dispute/withdraw", {}), (f"{d}/settlement", {"buyer_bps": 5000}),
              (f"{d}/settlement/accept", {"offer_id": "o"}), (f"{d}/settlement/withdraw", {}), (f"{d}/cancel", {}),
              (f"{d}/sign", {}), (f"{d}/fund", {}), (f"{d}/arbiter/draw", {}), (f"{d}/recover-deposit", {}),
              (f"{d}/payout-address", {"payout_address": "x"}), (f"{m}/retry-payout", {})]
    for path, body in routes:
        for who, codes in ((x, {404}), (bot, {403}), (kid, {403})):
            r = client.post(flow.B + path, headers=flow.auth(who), json=body)
            assert r.status_code in codes, f"{path} by {who.display_name}: {r.status_code} {r.text}"
    # the arbiter watches: no part of the work or the money before a dispute
    for path, body in routes:
        r = client.post(flow.B + path, headers=flow.auth(arb), json=body)
        assert r.status_code in (400, 403, 404, 409), f"{path} by the arbiter: {r.status_code}"
    call(client, "post", f"{m}/approve", b, 403)
    call(client, "post", f"{m}/deliver", a, 403)
    db.expire_all()
    assert flow.states(db, did) == ["delivered"]


def test_a_former_group_admin_loses_the_buyer_side(db, make_user, two):
    a, b = two
    group = create_group(db, "Lab", a.id)
    did = api.create_deal(db, a.id, b.id, "t", [{"amount_minor": 5}], buyer_group_id=group.id)["id"]
    second = make_user()
    add_member(db, group.id, second.id, role="admin")
    assert service.role_of(db, service.get_deal(db, did), second.id) == "buyer"
    from agora.core.models import GroupMember

    db.query(GroupMember).filter_by(group_id=group.id, user_id=a.id).delete()
    assert service.role_of(db, service.get_deal(db, did), a.id) is None


def test_the_history_never_names_staff_or_shows_their_notes(client, db, make_user, two):
    a, b = two
    staff = make_user("Case Worker")
    did = signed(db, a, b)
    service.fund(db, did, a.id)
    flow.hook(db, "funded", flow.hold(db, did), amount_minor=1)
    from agora.modules.escrow import webhooks

    webhooks.review_funding(db, did, staff.id, False, "looks like a stolen card")
    db.commit()
    for path in ("/audit", "/evidence-pack", ""):
        text = client.get(f"{flow.B}/deals/{did}{path}", headers=flow.auth(b)).text
        assert staff.id not in text and "stolen" not in text and "Case Worker" not in text


def test_a_draft_is_private_and_notifications_do_not_quote_it(client, db, make_user, two):
    a, b = two
    d = call(client, "post", "/deals", a, seller_id=b.id, title="Secret compound 7", milestones=[{"amount_minor": 5}])
    assert call(client, "get", "/deals", b) == []
    call(client, "post", f"/deals/{d['id']}/propose", a)
    mine = call(client, "get", "/deals", b)
    assert [x["title"] for x in mine] == ["Secret compound 7"] and mine[0]["your_turn"] and mine[0]["with_name"]
    note = flow.told(db, b, "escrow_proposed")
    assert note and "Secret" not in note[0].title + note[0].body


def test_a_draft_by_an_agent_belongs_to_its_owner(db, make_user, monkeypatch):
    owner, seller = make_user(), make_user()
    bot = make_user(is_agent=True, owner_user_id=owner.id)
    monkeypatch.setattr(agentspend, "authorize", lambda *a, **k: None)
    did = api.create_deal(db, bot.id, seller.id, "t", [{"amount_minor": 500}], agent_id=bot.id)["id"]
    deal = service.get_deal(db, did)
    assert deal.buyer_id == owner.id and flow.told(db, owner, "escrow_agent_draft")
    service.propose(db, did, owner.id)
    service.sign(db, did, owner.id)
    service.sign(db, did, seller.id)
    assert deal.state == "accepted"


# --- leaving --------------------------------------------------------------------------------------------
def test_leaving_ends_unpaid_deals_and_keeps_paid_ones_moving(db, make_user, two):
    a, b = two
    open_, paid = signed(db, a, b), delivered(db, a, b)
    settlement.open_dispute(db, paid, b.id, "my private words", None)
    flow.steps(db, paid)[0].evidence = {**flow.steps(db, paid)[0].evidence, "note": "my note"}
    from agora.modules.escrow import departure

    departure.leave(db, b.id)
    departure.leave(db, b.id)
    assert service.get_deal(db, open_).state == "cancelled" and service.get_deal(db, paid).state == "disputed"
    assert {n.text for n in db.query(EscrowDisputeNote).filter_by(author_id=b.id)} == {"[deleted]"}
    assert flow.steps(db, paid)[0].evidence["note"] == "[deleted]"
    assert len(flow.told(db, a, "escrow_party_left")) == 1


def test_an_arbiter_who_leaves_is_replaced(db, make_user, two):
    a, b = two
    arb = make_user()
    did = signed(db, a, b, arbiter=arb)
    from agora.modules.escrow import departure

    departure.leave(db, arb.id)
    deal = service.get_deal(db, did)
    assert deal.state == "proposed" and deal.meta["arbiter"]["status"] == "declined"


def test_my_data_has_my_words_only(db, two):
    a, b = two
    did = funded(db, a, b)
    settlement.open_dispute(db, did, a.id, "words of the buyer")
    assert "words of the buyer" in str(api.export_user_data(db, a.id)["escrow_dispute_notes"])
    assert not api.export_user_data(db, b.id)["escrow_dispute_notes"]


def test_receipts_add_up(db, two):
    a, b = two
    did = delivered(db, a, b, (600, 400))
    settlement.approve_release(db, did, flow.steps(db, did)[0].id, a.id)
    flow.pay(db)
    rows = views.receipts(db, service.get_deal(db, did))
    assert [(r["kind"], r["amount_minor"], r["status"]) for r in rows] == [("funding", 1000, "paid"), ("release", 600, "paid")]


def test_a_group_vote_is_shown_reused_and_bound_to_the_terms(client, db, make_user, two):
    a, b = two
    group = create_group(db, "Lab", a.id)
    did = signed(db, a, b, buyer_group_id=group.id)
    db.commit()
    first = call(client, "post", f"/deals/{did}/funding-vote", a, 201)
    assert call(client, "post", f"/deals/{did}/funding-vote", a, 201)["id"] == first["id"]
    vote = call(client, "get", f"/deals/{did}", a)["funding_vote"]
    assert vote["id"] == first["id"] and vote["status"] == "open" and vote["fits"]
    assert call(client, "get", f"/deals/{did}", b)["funding_vote"] is None  # how the group votes is the group's business
    arb = make_user()
    dealcard.nominate_arbiter(db, did, a.id, arb.id)
    db.commit()
    assert not call(client, "get", f"/deals/{did}", a)["funding_vote"]["fits"]
    assert call(client, "post", f"/deals/{did}/funding-vote", a, 201)["id"] != first["id"]


def test_a_draft_written_by_hand_is_listed_for_the_other_side_only_once_proposed(client, db, make_user):
    a, b = make_user(), make_user()
    body = {"seller_id": b.id, "title": "Quiet draft", "milestones": [{"amount_minor": 500, "description": "x"}]}
    deal = client.post("/v1/escrow/deals", json=body, headers=auth(a)).json()

    def listed(u):
        return [d["id"] for d in client.get("/v1/escrow/deals", headers=auth(u)).json()]

    assert listed(a) == [deal["id"]] and listed(b) == []
    assert client.post(f"/v1/escrow/deals/{deal['id']}/propose", headers=auth(a)).status_code == 200
    assert listed(b) == [deal["id"]]


def test_a_draft_made_by_another_feature_is_listed_for_both(client, db, make_user):
    from agora.modules.escrow import api

    a, b = make_user(), make_user()
    made = api.create_deal(db, a.id, b.id, "From a feature", [{"amount_minor": 500, "description": "x"}])
    db.commit()
    assert [d["id"] for d in client.get("/v1/escrow/deals", headers=auth(b)).json()] == [made["id"]]
