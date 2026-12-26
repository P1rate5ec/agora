"""Every route of the combined API, called by everyone who should not get past its front door.

Walks the app's real route table, so a route added tomorrow is covered without touching this file. Object-level rules
(is it yours, are you in that group) are in test_objects.py and in the replay plugin (replay.py)."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import agora
from agora.core.auth import DEACTIVATED_ROUTES, UNCHECKED_ROUTES
from tests.authz.gates import AGENT_MAY_WRITE, HUMAN_GATES, PUBLIC, STAFF, gate
from tests.authz.routes import all_routes
from tests.conftest import auth

ROUTES = all_routes()
MODULES = sorted({r.module for r in ROUTES})
GHOST = "0" * 32
# Every flag the code asks for is on: a switched-off feature answers 404 to everyone and would hide its gates.
FLAGS = {f for p in Path(agora.__file__).parent.rglob("*.py") for f in re.findall(r"AGORA_FLAG_[A-Z_]+", p.read_text("utf-8"))}


@pytest.fixture(scope="module")
def app_client():
    """One app for all calls: FastAPI prepares each route on first use, and a fresh app per case would take minutes."""
    from fastapi.testclient import TestClient

    from agora.core import http
    from agora.core.config import get_settings
    from agora.main import create_app

    async def always(*_a, **_k):
        return True

    mp = pytest.MonkeyPatch()
    for k, v in {"AGORA_FEATURES_ENABLED": "all", "AGORA_PAYMENTS_ACTIVATED": "1", "AGORA_MIN_AGE": "18",
                 **dict.fromkeys(FLAGS, "1")}.items():
        mp.setenv(k, v)
    mp.setattr(http, "allow_async", always)
    mp.setattr(http, "check_user_rate", lambda *_a, **_k: True)
    get_settings.cache_clear()
    try:
        with TestClient(create_app(), raise_server_exceptions=False) as c:
            yield c
    finally:
        mp.undo()
        get_settings.cache_clear()


def _url(path: str) -> str:
    return re.sub(r"\{[^}]+\}", GHOST, path)


def _call(client, r, headers=None):
    kw = {"json": {}} if r.method in ("POST", "PUT", "PATCH") else {}
    return client.request(r.method, _url(r.path), headers=headers or {}, follow_redirects=False, **kw)


def test_the_walk_sees_the_whole_api():
    assert len(ROUTES) > 1500
    assert len(MODULES) > 75


def test_public_routes_are_exactly_the_listed_ones():
    found = {r.key for r in ROUTES if gate(r) == "public"}
    assert found - set(PUBLIC) == set(), "routes without a sign-in that nobody justified in gates.PUBLIC"
    assert set(PUBLIC) - found == set(), "gates.PUBLIC names routes that are gone or now need a sign-in"


def test_routes_an_ai_agent_may_write_are_exactly_the_listed_ones():
    found = {r.key for r in ROUTES if r.method != "GET" and gate(r) == "signed_in"}
    assert found - set(AGENT_MAY_WRITE) == set(), "changing routes open to AI agents that nobody justified in gates.AGENT_MAY_WRITE"
    assert set(AGENT_MAY_WRITE) - found == set(), "gates.AGENT_MAY_WRITE names routes that are gone or changed"


def test_staff_paths_have_a_staff_gate():
    # "staff" of a member's own desk or lab, and reviews that are members' work, are not Agora staff.
    own = re.compile(r"^/v1/(frontdesk/desks|ftlabs/labs)/|/items/\{item_id\}/review$|/contributions/|/invitations/|/packages/")
    loose = [r.key for r in ROUTES if re.search(r"/(staff|admin|review|metrics|stats|outcomes)(/|$)", r.path)
             and not r.deps & STAFF and not own.search(r.path)]
    assert loose == []


@pytest.mark.parametrize("module", MODULES)
def test_who_is_turned_away_at_the_door(app_client, make_user, module):
    member, owner = make_user("Member"), make_user("Owner")
    people = {
        "unchecked": (auth(make_user("Unchecked", adult_confirmed=False, age_checked=False)), 403),
        "held": (auth(make_user("Held", adult_confirmed=False, age_checked=True)), 403),
        "banned": (auth(make_user("Banned", status="banned")), 403),
        "deactivated": (auth(make_user("Away", status="deactivated")), 403),
        "deleted": (auth(make_user("Gone", status="deleted")), 403),
        "unknown": ({"Authorization": "Bearer dev:nobody"}, 401),
        "junk": ({"Authorization": "Bearer junk"}, 401),
        "anon": ({}, 401),
    }
    agent = make_user("Agent", is_agent=True, owner_user_id=owner.id)
    boss_agent = make_user("Boss agent", is_agent=True, owner_user_id=owner.id, is_admin=True)
    wrong: list[str] = []

    def expect(r, who: str, headers, status: int) -> None:
        got = _call(app_client, r, headers)
        if got.status_code != status:
            wrong.append(f"{r.key} as {who}: {got.status_code}, expected {status}: {got.text[:100]}")

    for r in (x for x in ROUTES if x.module == module):
        g = gate(r)
        if g == "public":
            continue
        if g == "agent_token":  # a member's token is not an agent's
            for who, headers in (("anon", {}), ("member", auth(member)), ("agent account", auth(agent))):
                expect(r, who, headers, 401)
            continue
        for who, (headers, status) in people.items():
            route = (r.method, r.path)
            if (who in ("unchecked", "held") and route in UNCHECKED_ROUTES) or (who == "deactivated" and route in DEACTIVATED_ROUTES) \
                    or (who == "banned" and g == "banned_ok"):
                continue
            expect(r, who, headers, status)
        if g in HUMAN_GATES:
            expect(r, "agent", auth(agent), 403)
        if g in ("admin", "moderator"):
            expect(r, "member", auth(member), 403)
            expect(r, "agent with a staff role", auth(agent, "admin,moderator"), 403)
            expect(r, "agent marked admin", auth(boss_agent), 403)
        if g == "admin":
            expect(r, "moderator", auth(member, "moderator"), 403)
    assert wrong == [], f"{len(wrong)} wrong answers:\n" + "\n".join(wrong[:60])
