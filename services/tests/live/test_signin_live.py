"""The sign-in rules against a real Keycloak: every way in (password, passkey, outside provider, password reset) asks for
the second step a person has, on a realm imported from today's file and on an older one brought up to date by
infra/keycloak/apply_signin.py.

Opt-in, needs Docker (starting Keycloak takes one to several minutes):
    cd services && AGORA_LIVE_SIGNIN=1 .venv/bin/pytest tests/live/test_signin_live.py -q -p no:warnings
AGORA_KEYCLOAK_IMAGE picks another image than infra/live-local/compose.yml's; AGORA_LIVE_SIGNIN_REUSE=<container>:<port>
uses a Keycloak that already runs in dev mode (every realm in it except master is deleted)."""
from __future__ import annotations

import json
import os
import re
import shutil

import jwt
import pytest

from .signin_browser import App, Browser
from .signin_stack import APP_URL, REALM_FILE, Member, Stack, earlier

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_LIVE_SIGNIN") or not shutil.which("docker"),
                                reason="needs AGORA_LIVE_SIGNIN=1 and Docker")
PASSKEY, SECURITY_KEY = "webauthn-register-passwordless", "webauthn-register"
OLD_APP: dict[str, Member] = {}  # set up an app on the older realm, through the page, before it was brought up to date


@pytest.fixture(scope="module")
def stack():
    s = Stack()
    try:
        s.wait()
        yield s
    finally:
        s.close()


@pytest.fixture(scope="module", params=["imported", "brought-up-to-date"])
def kc(stack, request) -> Stack:
    file = json.loads(REALM_FILE.read_text())
    if request.param == "imported":
        stack.import_realm(file)
        return stack
    stack.import_realm(earlier(file))
    m = OLD_APP["member"] = stack.member(setup=True)
    _set_up_app(m, stack.sign_in(m))
    assert _app_settings(stack, m)["algorithm"] == "HmacSHA256"
    assert stack.apply("--check").returncode == 1
    assert _app_settings(stack, m)["algorithm"] == "HmacSHA256"
    done = stack.apply()
    assert done.returncode == 0, done.stdout + done.stderr
    return stack


def _set_up_app(m: Member, b: Browser) -> Browser:
    assert b.where == "otp-setup", b.text
    m.app = App(re.search(r'name="totpSecret" value="([^"]+)"', b.page)[1],
                "sha256" if "SHA256" in b.link("mode=manual").page else "sha1")
    return b.send({"totp": m.app.code(), "userLabel": "phone"}, "kc-totp-settings-form")


def _app_settings(kc: Stack, m: Member) -> dict:
    return json.loads(kc.credentials(m)["otp"]["credentialData"])


def _new_password(m: Member, b: Browser) -> Browser:
    assert b.where == "new-password", b.text
    m.password += "-new"
    return b.send({"password-new": m.password, "password-confirm": m.password}, "kc-passwd-update-form")


def _otp(m: Member, b: Browser) -> Browser:
    assert b.where == "otp", b.text
    return b.send({"otp": m.app.code()}, "kc-otp-login-form")


def _recovery_codes(kc: Stack, m: Member) -> list[str]:
    b = kc.sign_in(m)
    kc.open(b, kc_action="CONFIGURE_RECOVERY_AUTHN_CODES")
    assert b.where == "recovery-setup", b.text
    codes = re.search(r'name="generatedRecoveryAuthnCodes" value="([^"]+)"', b.page)[1].split(",")
    assert b.send({"kcRecoveryCodesConfirmationCheck": "on"}, "kc-recovery-codes-settings-form").where == "app", b.text
    return codes


# ---- the file and the script ------------------------------------------------------------------------------------------
def test_the_script_finds_nothing_left_to_change(kc):
    assert kc.apply("--check").returncode == 0, kc.apply("--check").stdout
    again = kc.apply()
    assert again.returncode == 0 and "already up to date" in again.stdout, again.stdout + again.stderr


def test_both_realms_have_the_same_flows(kc):
    file = json.loads(REALM_FILE.read_text())
    top = [f["alias"] for f in file["authenticationFlows"] if f["topLevel"]]

    def outline(alias: str) -> list[tuple]:
        flow = next(f for f in file["authenticationFlows"] if f["alias"] == alias)
        rows = []
        for e in sorted(flow["authenticationExecutions"], key=lambda e: e["priority"]):
            rows.append((e.get("flowAlias") or e["authenticator"], e["requirement"], e["priority"]))
            rows += outline(e["flowAlias"]) if e.get("flowAlias") else []
        return rows
    for alias in top:
        live = [(e["displayName"] if e.get("authenticationFlow") else e["providerId"], e["requirement"], e["priority"])
                for e in kc.admin("GET", f"/authentication/flows/{alias}/executions")]
        assert live == outline(alias), alias


# ---- authenticator app ------------------------------------------------------------------------------------------------
def test_new_member_sets_up_an_app_with_the_common_code_type(kc):
    m = kc.member(setup=True)
    assert _set_up_app(m, kc.sign_in(m)).where == "app"
    settings = _app_settings(kc, m)
    assert (settings["algorithm"], settings["digits"], settings["period"]) == ("HmacSHA1", 6, 30)
    b = kc.sign_in(m)
    assert b.where == "otp" and b.send({"otp": "000000"}).where == "otp"  # a wrong code stays on the page
    assert _otp(m, b).where == "app"


def test_apps_set_up_with_sha256_keep_working(kc):
    m = OLD_APP.get("member") or kc.member(app="sha256")
    assert _app_settings(kc, m)["algorithm"] == "HmacSHA256"
    assert _otp(m, kc.sign_in(m)).where == "app"
    b, link = kc.ask_reset(m)
    assert _new_password(m, _otp(m, b.go(link))).where == "app"
    assert _otp(m, kc.sign_in(m)).where == "app" and _app_settings(kc, m)["algorithm"] == "HmacSHA256"


# ---- password reset ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("same_browser", [True, False])
def test_reset_asks_for_the_app_code_and_keeps_the_app(kc, same_browser):
    m = kc.member(app="sha1")
    before, old_password = kc.credentials(m)["otp"], m.password
    b, link = kc.ask_reset(m)
    b = (b if same_browser else Browser(APP_URL)).go(link)
    if not same_browser and b.where == "other":  # Keycloak asks "click here to proceed" in another browser
        b.link("action-token")
    assert b.where == "otp", b.text
    assert b.send({"otp": "000000"}).where == "otp"
    assert _new_password(m, _otp(m, b)).where == "app", b.text
    assert kc.credentials(m)["otp"] == before
    assert kc.admin("GET", f"/users/{m.id}")["requiredActions"] == []
    assert _otp(m, kc.sign_in(m)).where == "app"
    m.password = old_password
    assert kc.sign_in(m).where == "sign-in"


def test_reset_without_the_code_changes_nothing(kc):
    m = kc.member(app="sha1")
    b, link = kc.ask_reset(m)
    b.go(link)
    for page in ("UPDATE_PASSWORD", "CONFIGURE_TOTP"):  # asking for a later page by address leads back to the code
        tab = re.search(r"tab_id=([\w\-]+)", b.page)[1]
        c = b.go(f"{kc.base}/realms/agora/login-actions/required-action?execution={page}&client_id=agora-web&tab_id={tab}")
        assert c.where not in ("app", "new-password", "otp-setup"), c.text
    assert _otp(m, kc.sign_in(m)).where == "app"  # still the old password


def test_wrong_codes_during_a_reset_lock_the_account_for_a_while(kc):
    m = kc.member(app="sha1")
    b, link = kc.ask_reset(m)
    b.go(link)
    for _ in range(5):
        if b.where == "otp":
            b.send({"otp": "000000"}, "kc-otp-login-form")
    assert kc.admin("GET", f"/attack-detection/brute-force/users/{m.id}")["disabled"] is True
    if b.where == "otp":
        assert _otp(m, b).where != "new-password", b.text


def test_reset_without_a_second_step_goes_on_as_before(kc):
    m = kc.member()
    b, link = kc.ask_reset(m)
    assert _new_password(m, b.go(link)).where == "app"
    m = kc.member(setup=True)
    b, link = kc.ask_reset(m)
    assert _set_up_app(m, _new_password(m, b.go(link))).where == "app"
    assert _otp(m, kc.sign_in(m)).where == "app"


@pytest.mark.parametrize("action", [PASSKEY, SECURITY_KEY])
def test_reset_asks_for_a_passkey_or_security_key(kc, action):
    m = kc.member()
    key = kc.add_key(m, action)
    b, link = kc.ask_reset(m)
    assert b.go(link).where == "key", b.text
    assert _new_password(m, key.answer(b, m.id)).where == "app"


def test_reset_and_sign_in_take_a_recovery_code(kc):
    m = kc.member()
    codes = _recovery_codes(kc, m)
    b, link = kc.ask_reset(m)
    assert b.go(link).where == "recovery", b.text
    assert b.send({"recoveryCodeInput": "WRONG-CODE"}).where == "recovery"
    assert _new_password(m, b.send({"recoveryCodeInput": codes[0]})).where == "app", b.text
    assert kc.sign_in(m).send({"recoveryCodeInput": codes[1]}).where == "app"


# ---- outside providers ------------------------------------------------------------------------------------------------
def test_outside_provider_asks_for_the_app_code(kc):
    m = kc.member(app="sha1")
    b = kc.via_provider(kc.outside(m))
    assert b.where == "otp" and b.send({"otp": "000000"}).where == "otp", b.text
    assert _otp(m, b).where == "app"
    assert jwt.decode(kc.token(b)["access_token"], options={"verify_signature": False})["sub"] == m.id


def test_outside_provider_asks_for_a_passkey(kc):
    m = kc.member()
    key = kc.add_key(m, PASSKEY)
    b = kc.via_provider(kc.outside(m))
    assert b.where == "key", b.text
    assert key.answer(b, m.id).where == "app"


def test_outside_provider_without_a_second_step(kc):
    assert kc.via_provider(kc.outside(kc.member())).where == "app"
    m = kc.member(setup=True)  # the rule: an app is set up at the next sign-in, whichever way in
    o = kc.outside(m)
    assert _set_up_app(m, kc.via_provider(o)).where == "app"
    assert _otp(m, kc.via_provider(o)).where == "app"


def test_newcomer_from_an_outside_provider_sets_up_an_app(kc):
    o = kc.outside()
    b = kc.via_provider(o)
    if b.where == "profile":
        b.send({}, "kc-idp-review-profile-form")
    b.go(kc.inbox.link(o.email))  # the provider's word for the address is not taken: confirm it
    m = Member(kc.admin("GET", f"/users?email={o.email}")[0]["id"], o.name, o.email, "")
    assert _set_up_app(m, b).where == "app"
    assert _otp(m, kc.via_provider(o)).where == "app"


def test_linking_an_outside_sign_in_by_mail_still_asks_for_the_second_step(kc):
    m = kc.member(app="sha1")
    b = kc.via_provider(kc.outside(email=m.email))
    if b.where == "profile":
        b.send({}, "kc-idp-review-profile-form")
    action = re.search(r'<button[^>]*value="linkAccount"', b.page)
    assert action, b.text
    had = kc.inbox.count(m.email)
    b.send({"submitAction": "linkAccount"})
    b.go(kc.inbox.link(m.email, had))
    if b.where == "other":
        b.link("action-token")
    assert b.where == "otp", b.text
    assert _otp(m, b).where == "app"


# ---- passkeys ---------------------------------------------------------------------------------------------------------
def test_a_passkey_counts_as_both_steps(kc):
    m = kc.member(app="sha1")
    key = kc.add_key(m, PASSKEY)
    assert key.answer(kc.open(), m.id).where == "app"  # "Use a saved passkey" on the sign-in form: no code
    b = kc.sign_in(m)  # with the password, the second step is the code or the passkey
    assert b.where in ("otp", "key"), b.text
    if b.where == "otp":
        b.choose("Passkey")
    assert key.answer(b, m.id).where == "app"


def test_a_security_key_is_asked_after_the_password(kc):
    m = kc.member()
    key = kc.add_key(m, SECURITY_KEY)
    b = kc.sign_in(m)
    assert b.where == "key" and key.answer(b, m.id).where == "app", b.text


# ---- staff ------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("role", ["admin", "moderator"])
def test_staff_show_their_factor_on_every_way_in(kc, role):
    m = kc.member(app="sha1", role=role)
    o = kc.outside(m)
    b, link = kc.ask_reset(m)
    for way, page in (("password", kc.sign_in(m)), ("provider", kc.via_provider(o)), ("reset", b.go(link))):
        page = _otp(m, page)
        if way == "reset":
            page = _new_password(m, page)
        assert page.where == "app", (way, page.text)
        claims = jwt.decode(kc.token(page)["access_token"], options={"verify_signature": False})
        assert "otp" in claims["amr"] and role in claims["realm_access"]["roles"], (way, claims)


@pytest.mark.parametrize("role", ["admin", "moderator"])
def test_staff_without_their_factor_do_not_get_in(kc, role):
    m = kc.member(role=role)
    b, link = kc.ask_reset(m)
    for page in (kc.sign_in(m), kc.via_provider(kc.outside(m)), b.go(link)):
        assert page.where in ("error", "other") and page.status >= 400, page.text


def test_a_passkey_alone_is_not_enough_for_staff(kc):
    m = kc.member(app="sha1")
    key = kc.add_key(m, PASSKEY)
    kc.admin("POST", f"/users/{m.id}/role-mappings/realm", [kc.admin("GET", "/roles/admin")])
    assert _otp(m, key.answer(kc.open(), m.id)).where == "app"


# ---- session length ---------------------------------------------------------------------------------------------------
def test_keep_me_signed_in_lasts_longer(kc):
    m = kc.member()
    assert kc.token(kc.sign_in(m))["refresh_expires_in"] <= 1800
    assert kc.token(kc.sign_in(m, rememberMe="on"))["refresh_expires_in"] == pytest.approx(604800, abs=60)
