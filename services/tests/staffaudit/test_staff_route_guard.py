"""Every staff route in the modules: refused for members, for an AI agent even when its token carries the role, and
(admin routes) for moderators. The list comes from the app itself, so a new staff route is covered at once."""
from __future__ import annotations

import re

from fastapi.testclient import TestClient

from agora.core.auth import require_admin, require_moderator
from tests.account.route_tiers import RouteInfo, routes
from tests.conftest import auth

ADMIN, MOD = require_admin.__name__, require_moderator.__name__
CORE = "agora.core"  # /v1/admin/release and /v1/admin/health are core routes (read-only)


def staff_routes() -> list[RouteInfo]:
    return [r for r in routes() if (ADMIN in r.deps or MOD in r.deps) and r.module.startswith("agora.modules.")]


def _call(client: TestClient, r: RouteInfo, headers: dict[str, str]) -> int:
    path = re.sub(r"\{[^}]+\}", "x", r.path)
    return client.request(r.method, path, headers=headers, json={} if r.method != "GET" else None).status_code


def test_every_module_staff_route_needs_a_person() -> None:
    human = {"staff_human", "admin_human", "human_admin", "require_human", "require_adult_human"}
    assert not [f"{r.method} {r.path}" for r in staff_routes() if not (human & r.deps)]


def test_member_agent_and_moderator_are_refused(client, make_user, monkeypatch) -> None:
    monkeypatch.setenv("AGORA_FLAG_WORKSPACE_SPONSORS", "1")  # off, a signed-in caller would get 404 before the 403
    member, mod = make_user("Member"), make_user("Mod")
    bot = make_user("Bot", is_agent=True, owner_user_id=member.id)
    found = staff_routes()
    assert len(found) > 60
    live = [r for r in found if _call(client, r, {}) != 404]  # a module or flag that is off answers 404 to everyone
    assert len(live) > 40
    for r in live:
        where = f"{r.method} {r.path}"
        assert _call(client, r, auth(member)) == 403, where
        assert _call(client, r, auth(bot, "admin,moderator")) == 403, where
        if ADMIN in r.deps:
            assert _call(client, r, auth(mod, "moderator")) == 403, where
