"""Launch guarantee B: one age gate. Every mutating route of every module that is on at launch refuses a human who
has not passed the sign-up age check (core.auth.age_passed), and a 13-17 account while the minimum age is 18.

Walks the app's real route table. A route that answers without identifying the caller must be on the explicit,
justified allow-list below; anything else is a gap."""
from __future__ import annotations

import functools
import json
import re

import pytest

from agora.core import release
from agora.core.auth import AGE_CHECK_DETAIL, UNCHECKED_ROUTES
from tests.conftest import auth

MUTATING = ("POST", "PUT", "PATCH", "DELETE")

# Mutating routes an account without a passed age check may use. Each is either its way through the check, its own
# data-protection rights, or a route that never identifies the caller (its own secret or signature authorises it).
ALLOWED = {
    **{route: "core.auth.UNCHECKED_ROUTES: finish the age check, export or delete the account, (de)activate"
       for route in UNCHECKED_ROUTES if route[0] in MUTATING},
    ("POST", "/v1/account/keycloak/events"): "identity-provider webhook: no member token, its own signature",
    ("POST", "/v1/bridge/mastodon/events"): "feed engine webhook: no member token, its own signature",
    ("POST", "/v1/bridge/zulip/events"): "chat engine webhook: no member token, its own shared secret",
    ("POST", "/v1/notifications/unsubscribe"): "one-click e-mail unsubscribe from a signed link (anti-spam law)",
    ("POST", "/v1/notifications/mail-events"): "mail provider webhook (bounces, complaints): its own shared secret",
    ("POST", "/v1/notifications/relay/zulip"): "chat engine push relay: no member token, its own shared secret",
    ("POST", "/v1/support/contact"): "signed-out contact form: reaches staff only (a held account is told to use it)",
    ("POST", "/v1/support/crash"): "anonymous count of error pages: a route pattern and a digest, any sign-in is ignored",
    ("POST", "/v1/waitlist/join"): "signed-out waitlist (public front door, before any account exists)",
    ("POST", "/v1/waitlist/confirm"): "waitlist e-mail confirmation from a signed link",
    ("POST", "/v1/waitlist/invites/check"): "does an invite code work (before any account exists; uses nothing up)",
    ("POST", "/v1/waitlist/unsubscribe"): "waitlist removal from a signed link",
    ("POST", "/v1/waitlist/unsubscribe/one-click"): "waitlist one-click removal (RFC 8058)",
}


def _flatten(routes, prefix: str = ""):
    for r in routes:
        ctx = getattr(r, "include_context", None)
        if ctx is not None:
            yield from _flatten(r.original_router.routes, prefix + ctx.prefix)
        elif hasattr(r, "endpoint"):
            yield prefix + r.path, r


@functools.lru_cache(maxsize=1)
def _mutating_on_routes() -> tuple[tuple[str, str, str], ...]:
    from agora.main import create_app

    manifest = json.loads(release.DEFAULT_MANIFEST.read_text())["modules"]
    on = {n for n, e in manifest.items() if e["channel"] != "off"}
    out = []
    for path, r in _flatten(create_app().routes):
        m = release.module_of(getattr(r.endpoint, "__module__", "") or "")
        if m not in on:
            continue
        for method in sorted(set(getattr(r, "methods", None) or ()) & set(MUTATING)):
            out.append((m, method, path))
    return tuple(sorted(out))


ROUTES = _mutating_on_routes()


@pytest.fixture
def launch(monkeypatch):
    """The launch manifest as a new environment gets it (same as tests/release/conftest.py)."""
    import os

    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "launch")
    for key in list(os.environ):
        if key.startswith(("AGORA_FEATURE_", "AGORA_RELEASE_", "AGORA_PAYMENTS_ACTIVATED")):
            monkeypatch.delenv(key, raising=False)
    release.reload()
    yield monkeypatch
    release.reload()


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "x", path)


def _quiet_limits(monkeypatch) -> None:
    from agora.core import http, ratelimit

    async def always(*_a, **_k):
        return True

    monkeypatch.setattr(http, "allow_async", always)
    monkeypatch.setattr(ratelimit, "check_user_rate", lambda *_a, **_k: True)


def test_the_walk_sees_the_launch_modules():
    modules = {m for m, _, _ in ROUTES}
    assert {"requests", "groups", "feed", "chat", "questions", "profile", "moderation"} <= modules
    assert len(ROUTES) > 150


def test_allow_list_names_real_routes_only():
    real = {(method, path) for _, method, path in ROUTES}
    stale = [r for r in ALLOWED if r not in real]
    assert stale == [], stale


@pytest.mark.parametrize("module", sorted({m for m, _, _ in ROUTES}))
@pytest.mark.parametrize("who", ["never_checked", "held_teen"])
def test_unchecked_account_is_refused_on_every_mutating_route(launch, client, make_user, monkeypatch, module, who):
    _quiet_limits(monkeypatch)
    if who == "never_checked":
        user = make_user("Unchecked", adult_confirmed=False, age_checked=False)
    else:  # passed as 13-17 under the old rule; the minimum is 18 now and the hold job has not run yet
        monkeypatch.setenv("AGORA_MIN_AGE", "18")
        user = make_user("Teen", adult_confirmed=False, age_checked=True)
    gaps = []
    for m, method, path in ROUTES:
        if m != module or (method, path) in ALLOWED:
            continue
        r = client.request(method, _concrete(path), headers=auth(user), content=b"{}")
        refused = r.status_code == 403 and r.json().get("detail") == AGE_CHECK_DETAIL
        if not refused:
            gaps.append((method, path, r.status_code, r.text[:120]))
    assert gaps == [], gaps


def test_unchecked_account_reaches_its_own_allowed_routes(launch, client, make_user, monkeypatch):
    _quiet_limits(monkeypatch)
    user = make_user("Unchecked", adult_confirmed=False, age_checked=False)
    for method, path in [("GET", "/v1/account/me"), ("POST", "/v1/account/export")]:
        r = client.request(method, path, headers=auth(user))
        assert r.status_code != 403 or r.json().get("detail") != AGE_CHECK_DETAIL, (method, path)
