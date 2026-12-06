"""18+ gate (DEF-001, review finding 8): every member action that contacts others or joins things refuses a member
who has not confirmed 18+, with the same message, before anything else happens."""
from __future__ import annotations

import pytest
from fastapi.routing import APIRoute

from agora.core.auth import require_adult_human
from agora.modules.account.api import ADULT_DETAIL, is_adult, require_adult
from tests.conftest import auth

FLAGS = ["IDEAMARKET", "LOOKTHENPAY", "BLINDVALIDATION", "GRANTSHELF", "LABREFS"]

# The routes the review named, and the categories of the brief: they must stay gated.
MUST_GATE = {
    ("POST", "/v1/requests"), ("POST", "/v1/requests/{request_id}/accept"),
    ("POST", "/v1/groups"), ("POST", "/v1/groups/{group_id}/invites"), ("POST", "/v1/groups/invites/{invite_id}/accept"),
    ("POST", "/v1/groups/{group_id}/join-requests"),
    ("POST", "/v1/feed/posts"), ("POST", "/v1/feed/follow/{user_id}"),
    ("POST", "/v1/overmyshoulder/requests"), ("POST", "/v1/outsideear/requests"),
    ("POST", "/v1/outsideear/conversations/{conv_id}/messages"), ("POST", "/v1/secondopinion/escalations"),
    ("POST", "/v1/escrow/deals"), ("POST", "/v1/escrow/deals/{deal_id}/fund"), ("POST", "/v1/ideamarket/ideas"),
    ("POST", "/v1/lookthenpay/listings/{listing_id}/purchase"), ("POST", "/v1/agents/approvals/{approval_id}/approve"),
    ("POST", "/v1/assists"), ("POST", "/v1/missingpiece/requests"), ("POST", "/v1/settleit/disputes"),
    # review 736d350 round 2 #5
    ("POST", "/v1/paperrooms"), ("POST", "/v1/tickles"), ("POST", "/v1/tickles/{tickle_id}/proposals"),
    ("POST", "/v1/manyhands/studies/{sid}/join"), ("POST", "/v1/manyhands/studies/{sid}/recruit"),
    ("POST", "/v1/publishing/manuscripts/{ms_id}/invitations"), ("POST", "/v1/publishing/invitations/{inv_id}/respond"),
    ("POST", "/v1/secondopinion/escalations/{escalation_id}/claim"), ("POST", "/v1/labrefs/inquiries"),
    ("POST", "/v1/favorloops/loops/{loop_id}/respond"), ("POST", "/v1/coldread/submissions"),
    ("POST", "/v1/datafinder/hits/{hit_id}/request"), ("POST", "/v1/pilotmatch/invites/{invite_id}/accept"),
    ("POST", "/v1/handover/offers/{match_id}/accept"), ("POST", "/v1/proam/requests/{rid}/claim"),
    ("POST", "/v1/feed/posts/{status_id}/discuss"), ("POST", "/v1/feed/groups/{group_id}/share-summary"),
}


def _gated_routes() -> list[tuple[str, str]]:
    from agora.main import create_app, load_modules

    load_modules()
    out = []
    routes: list[tuple[str, APIRoute]] = []
    for r in create_app().routes:
        if isinstance(r, APIRoute):
            routes.append(("", r))
        elif hasattr(r, "original_router"):  # FastAPI >= 0.160 keeps included routers as one entry
            routes.extend(("/v1", x) for x in r.original_router.routes if isinstance(x, APIRoute))
    for prefix, r in routes:
        calls = set()
        stack = list(r.dependant.dependencies)
        while stack:
            d = stack.pop()
            calls.add(d.call)
            stack.extend(d.dependencies)
        if calls & {require_adult, require_adult_human}:
            out.extend((m, prefix + r.path) for m in r.methods)
    return sorted(out)


GATED = _gated_routes()


def test_named_routes_are_gated():
    assert MUST_GATE <= set(GATED), sorted(MUST_GATE - set(GATED))


@pytest.mark.parametrize("method,path", GATED, ids=[f"{m} {p}" for m, p in GATED])
def test_minor_or_unconfirmed_member_is_refused(method, path, client, make_user, monkeypatch):
    for f in FLAGS:
        monkeypatch.setenv(f"AGORA_FLAG_{f}", "1")
    kid = make_user("Not confirmed", adult_confirmed=False)
    url = path.replace("{", "").replace("}", "")  # any id: the gate runs before the route looks anything up
    r = client.request(method, url, json={}, headers=auth(kid))
    assert r.status_code == 403 and r.json()["detail"] == ADULT_DETAIL, (r.status_code, r.text[:200])


def test_confirmed_member_passes_the_gate(client, make_user):
    adult, other = make_user("Adult"), make_user("Other")
    r = client.post("/v1/groups", json={"name": "Lab"}, headers=auth(adult))
    assert r.status_code == 201
    r = client.post("/v1/requests", json={"to_user_id": other.id, "note": "Hello, I read your paper on soils."}, headers=auth(adult))
    assert r.status_code != 403, r.text


def test_agents_count_as_adult_only_through_their_owner(db, make_user):
    owner = make_user("Owner")
    minor_owner = make_user("Minor", adult_confirmed=False)
    agent = make_user("Agent", is_agent=True, owner_user_id=owner.id, adult_confirmed=False)
    orphan = make_user("Orphan agent", is_agent=True, owner_user_id=minor_owner.id, adult_confirmed=False)
    assert is_adult(db, owner.id) and is_adult(db, agent.id)
    assert not is_adult(db, minor_owner.id) and not is_adult(db, orphan.id)


def test_agent_with_adult_owner_may_create_an_escalation_minor_owner_may_not(client, make_user):
    owner, minor_owner = make_user("Owner"), make_user("Minor", adult_confirmed=False)
    agent = make_user("Agent", is_agent=True, owner_user_id=owner.id, adult_confirmed=False)
    agent2 = make_user("Agent 2", is_agent=True, owner_user_id=minor_owner.id, adult_confirmed=False)
    body = {"question": "Is this regression specified correctly?"}
    assert client.post("/v1/secondopinion/escalations", json=body, headers=auth(agent2)).status_code == 403
    assert client.post("/v1/secondopinion/escalations", json=body, headers=auth(agent)).json().get("detail") != ADULT_DETAIL
