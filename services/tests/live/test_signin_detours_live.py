"""Turns people can take on the way in, against a real Keycloak: going back, a second tab, another browser, a page asked for
by address, two ways in at once. None of them ends signed in, or with another password or factor, without the second step.
Runs with test_signin_live.py (see there)."""
from __future__ import annotations

import re
import secrets
from urllib.parse import urlencode

import pytest

from .signin_browser import Browser
from .signin_stack import (
    APP_URL,
    PASSKEY,
    SECURITY_KEY,
    Member,
    Stack,
    enter_code,
    new_password,
    recovery_codes,
    set_up_app,
    signin_live,
)

pytestmark = signin_live
INSIDE = ("app", "new-password", "otp-setup", "key-setup", "recovery-setup")
PAGES = ("CONFIGURE_TOTP", PASSKEY, SECURITY_KEY, "CONFIGURE_RECOVERY_AUTHN_CODES", "UPDATE_PASSWORD")


def _half_way(kc: Stack, m: Member, way: str) -> Browser:
    """In front of the second step: after the password, after an outside provider, or after the link of a reset mail."""
    if way == "password":
        b = kc.sign_in(m)
    elif way == "provider":
        b = kc.via_provider(kc.outside(m))
    else:
        b, link = kc.ask_reset(m)
        b.go(link)
    assert b.where == "otp", (way, b.text)
    return b


def _unchanged(kc: Stack, m: Member, before: dict) -> None:
    assert kc.credentials(m) == before
    assert enter_code(m, kc.sign_in(m)).where == "app"


ways = pytest.mark.parametrize("way", ["password", "provider", "reset"])


@ways
def test_no_page_by_address_before_the_second_step(kc, way):
    m = kc.member(app="sha1")
    before = kc.credentials(m)
    b = _half_way(kc, m, way)
    at = {k: re.search(rf"[?&;]{k}=([^&\"]+)", b.page + b.url)[1] for k in ("tab_id", "client_data")}
    base = f"{kc.base}/realms/agora"
    here = f"client_id=agora-web&tab_id={at['tab_id']}&client_data={at['client_data']}"
    addresses = [f"{base}/login-actions/required-action?execution={p}&{here}" for p in PAGES]
    addresses += [f"{base}/login-actions/{p}?{here}" for p in (
        "required-action", "authenticate", "reset-credentials", "registration", "post-broker-login", "first-broker-login",
        "restart", "detached-info")]
    addresses += [f"{base}/broker/after-{p}-broker-login?{here}" for p in ("post", "first")]
    addresses += [f"{base}/account/", f"{base}/login-actions/action-token?{here}"]
    for address in addresses:
        c = b.go(address)
        assert c.where not in INSIDE, (address, c.text)
        assert not any("IDENTITY" in name for path, name in b.jar if "/agora" in path), address  # not signed in
    _unchanged(kc, m, before)


@ways
def test_a_second_tab_starts_from_the_beginning(kc, way):
    m = kc.member(app="sha1")
    before = kc.credentials(m)
    b = _half_way(kc, m, way)
    page, url = b.page, b.url
    assert kc.open(b).where == "sign-in", b.text
    assert kc.open(b, prompt="none").where == "error" and "login_required" in b.url
    for action in PAGES:  # "set up an app" and the like, asked for by the app
        assert kc.open(b, kc_action=action).where == "sign-in", b.text
    other = kc.outside()  # somebody else's outside sign-in in the second tab
    b.jar = {k: v for k, v in b.jar.items() if "/outside" not in k[0]}
    kc.open(b, kc_idp_hint="orcid").send({"username": other.name, "password": other.password}, "kc-form-login")
    assert b.where != "app", b.text
    b.page, b.url = page, url  # back to the first tab: still the code page, and a wrong code stays wrong
    assert b.send({"otp": "000000"}).where not in INSIDE, b.text
    _unchanged(kc, m, before)


@ways
def test_starting_over_forgets_the_first_step(kc, way):
    m = kc.member(app="sha1")
    b = _half_way(kc, m, way).link("login-actions/restart")
    assert b.where in ("sign-in", "otp"), b.text  # after a password the form asks for it again
    if b.where == "otp":
        assert b.send({"otp": "000000"}).where == "otp"
    else:
        assert b.send({"username": m.name, "password": "wrong"}, "kc-form-login").where == "sign-in"
    assert kc.open(b).where == "sign-in"


def test_a_password_and_a_reset_in_the_same_browser(kc):
    m = kc.member(app="sha1")
    before = kc.credentials(m)
    b = kc.sign_in(m)
    had = kc.inbox.count(m.email)
    kc.open(b).link("reset-credentials").send({"username": m.name}, "kc-reset-password-form")
    b.go(kc.inbox.link(m.email, had))
    assert b.where == "otp", b.text
    kc.open(b, kc_idp_hint="orcid")  # and an outside sign-in on top
    o = kc.outside(m)
    if b.where == "sign-in":
        b.send({"username": o.name, "password": o.password}, "kc-form-login")
    assert b.where == "otp", b.text
    _unchanged(kc, m, before)


def test_a_reset_link_works_once(kc):
    m = kc.member(app="sha1")
    b, link = kc.ask_reset(m)
    new_password(m, enter_code(m, b.go(link)))
    assert b.where == "app", b.text
    again = Browser(APP_URL).go(link)
    assert again.where not in INSIDE and again.where != "otp", again.text


def test_a_password_reset_signs_other_devices_out(kc):
    m = kc.member(app="sha1")
    old = kc.token(enter_code(m, kc.sign_in(m)))
    b, link = kc.ask_reset(m)
    page = enter_code(m, b.go(link))
    m.password += "-new"
    assert 'name="logout-sessions"' in page.page
    page.send({"password-new": m.password, "password-confirm": m.password, "logout-sessions": "on"}, "kc-passwd-update-form")
    r = kc.http.post(f"{kc.base}/realms/agora/protocol/openid-connect/token", data={
        "grant_type": "refresh_token", "client_id": "agora-web", "refresh_token": old["refresh_token"]})
    assert r.status_code == 400, r.text


def test_the_app_asked_for_at_sign_in_cannot_be_put_off(kc):
    for extra in ({}, {"kc_action": "CONFIGURE_TOTP"}, {"kc_action": "UPDATE_PASSWORD"}, {"kc_action": PASSKEY}):
        m = kc.member(setup=True)
        b = kc.open(**extra).send({"username": m.name, "password": m.password}, "kc-form-login")
        for _ in range(3):
            if b.where in ("app", "error"):
                break
            b.send({"cancel-aia": "true"}, None)
        assert b.where != "app", (extra, b.text)
        assert kc.open(b).where != "app", (extra, b.text)
        assert kc.open(b, prompt="none").where != "app", (extra, b.url)
        assert set_up_app(m, kc.sign_in(m)).where == "app"


def test_another_factor_does_not_push_the_first_one_out(kc):
    m = kc.member(app="sha1")
    codes = recovery_codes(kc, m, enter_code(m, kc.sign_in(m)))
    kc.add_key(m, SECURITY_KEY)
    assert set(kc.credentials(m)) == {"password", "otp", "recovery-authn-codes", "webauthn"}
    b = kc.sign_in(m)
    for _ in range(2):  # a recovery code works once
        b = kc.sign_in(m)
        b.choose(next(t for t in b.another_way() if "ecovery" in t))
        b.send({"recoveryCodeInput": codes[0]})
    assert b.where == "recovery", b.text
    assert b.send({"recoveryCodeInput": codes[1]}).where == "app", b.text


def test_a_token_of_the_app_does_not_remove_a_factor(kc):
    m = kc.member(app="sha1")
    recovery_codes(kc, m, enter_code(m, kc.sign_in(m)))
    kc.add_key(m, SECURITY_KEY)
    kc.add_key(m, PASSKEY)
    b = kc.sign_in(m)
    token = kc.token(enter_code(m, b))["access_token"]
    for kind, c in (before := kc.credentials(m)).items():
        r = kc.http.delete(f"{kc.base}/realms/agora/account/credentials/{c['id']}", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code >= 400, (kind, r.status_code)
    assert kc.credentials(m) == before


def test_no_client_takes_a_password_directly(kc):
    m = kc.member()
    url = f"{kc.base}/realms/agora/protocol/openid-connect"
    for c in kc.admin("GET", "/clients"):
        if c["clientId"] in ("realm-management", "broker"):  # Keycloak's own, their secrets are not shown
            continue
        secret = kc.admin("GET", f"/clients/{c['id']}/client-secret").get("value") if not c["publicClient"] else None
        login = {"client_id": c["clientId"], **({"client_secret": secret} if secret else {})}
        r = kc.http.post(f"{url}/token", data={"grant_type": "password", "username": m.name, "password": m.password, **login})
        assert r.status_code in (400, 401) and "access_token" not in r.text, (c["clientId"], r.text)
        r = kc.http.post(f"{url}/auth/device", data=login)
        assert r.status_code in (400, 401), (c["clientId"], r.text)


@pytest.mark.parametrize("role", ["admin", "moderator"])
def test_staff_do_not_get_a_factor_by_another_way(kc, role):
    """Staff without a factor: no page to set one up; with one: a recovery code or passkey does not stand in for it."""
    m = kc.member(role=role)
    b = kc.sign_in(m)
    for action in PAGES:
        assert kc.open(b, kc_action=action).where not in INSIDE, b.text
        b.send({"username": m.name, "password": m.password}, "kc-form-login") if b.where == "sign-in" else None
        assert b.where not in INSIDE, b.text
    m = kc.member(app="sha1")
    recovery_codes(kc, m, enter_code(m, kc.sign_in(m)))
    kc.add_key(m, PASSKEY)
    kc.admin("POST", f"/users/{m.id}/role-mappings/realm", [kc.admin("GET", f"/roles/{role}")])
    link_browser, link = kc.ask_reset(m)
    for page in (kc.sign_in(m), kc.via_provider(kc.outside(m)), link_browser.go(link)):
        assert page.where == "otp" and not page.another_way(), page.text


def test_the_second_step_after_a_provider_belongs_to_its_browser(kc):
    m = kc.member(app="sha1")
    b = _half_way(kc, m, "provider")
    thief = Browser(APP_URL)
    assert thief.go(b.url).where not in (*INSIDE, "otp"), thief.text
    action = re.search(r'action="([^"]*login-actions[^"]*)"', b.page)[1].replace("&amp;", "&")
    assert thief.go(action, {"otp": m.app.code()}).where not in INSIDE, thief.text


def test_a_new_address_is_confirmed_before_the_first_visit(kc):
    kc.admin("PUT", "", {"registrationAllowed": True})
    name, password = "n" + secrets.token_hex(5), "Pw-" + secrets.token_urlsafe(16)
    email = f"{name}@example.org"
    b = kc.open().link("registration")
    b.send({"username": name, "email": email, "firstName": "New", "lastName": "Person", "password": password,
            "password-confirm": password}, "kc-register-form")
    if "password" in b.page and b.where == "new-password":
        b.send({"password-new": password, "password-confirm": password}, "kc-passwd-update-form")
    assert "verify your email" in b.text.lower(), b.text
    assert kc.open(b).where != "app", b.text
    m = Member(kc.admin("GET", f"/users?{urlencode({'email': email})}")[0]["id"], name, email, password)
    b.go(kc.inbox.link(email))
    assert set_up_app(m, b).where == "app", b.text
    assert kc.admin("GET", f"/users/{m.id}")["emailVerified"] is True
