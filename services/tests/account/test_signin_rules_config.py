"""The sign-in rules of the checked-in realm file: the second step on every way in, the pages after sign-in, the
authenticator-app settings and session lengths. The same rules against a real Keycloak: tests/live/test_signin_live.py."""
from __future__ import annotations

import json
import re

import pytest

from .test_engine_gate_config import INFRA, REALM, _cfg, _flow

MEMBER_STEPS = {"browser": "agora-member-otp", "reset": "agora-reset-member-step",
                "post-broker": "agora-post-broker-member-step"}
STAFF_STEPS = {"browser": "agora-staff-mfa-{}", "reset": "agora-reset-mfa-{}", "post-broker": "agora-post-broker-mfa-{}"}
PARENTS = {"browser": "agora-browser forms", "reset": "agora-reset-credentials", "post-broker": "agora-post-broker"}
MEMBER_FACTORS = {"auth-otp-form", "webauthn-authenticator", "webauthn-authenticator-passwordless",
                  "auth-recovery-authn-code-form"}


@pytest.fixture(scope="module")
def realm() -> dict:
    return json.loads(REALM.read_text())


def _steps(realm: dict, alias: str) -> list[dict]:
    return sorted(_flow(realm, alias)["authenticationExecutions"], key=lambda e: e["priority"])


@pytest.mark.parametrize("where", MEMBER_STEPS)
def test_members_show_the_second_step_they_have(realm, where):
    steps = _steps(realm, MEMBER_STEPS[where])
    conditions = [s for s in steps if s["authenticator"].startswith("conditional-")]
    factors = steps[len(conditions):]
    assert steps[:len(conditions)] == conditions and all(s["requirement"] == "REQUIRED" for s in conditions)
    assert conditions[0]["authenticator"] == "conditional-user-configured"  # nobody without one is asked
    skipped = [_cfg(realm, s["authenticatorConfig"]) for s in conditions[1:]]
    staff = [{"condUserRole": r, "negate": "true"} for r in ("admin", "moderator")]  # they have their own step
    passkey = [{"credentials": "webauthn-passwordless", "included": "false"}] if where == "browser" else []
    assert skipped == staff + passkey
    assert {s["authenticator"] for s in factors} == MEMBER_FACTORS
    assert all(s["requirement"] == "ALTERNATIVE" for s in factors)


@pytest.mark.parametrize("where", STAFF_STEPS)
@pytest.mark.parametrize("role", ["admin", "moderator"])
def test_staff_need_a_security_key_or_an_app(realm, where, role):
    condition, factor = _steps(realm, STAFF_STEPS[where].format(role))
    assert condition["authenticator"] == "conditional-user-role" and condition["requirement"] == "REQUIRED"
    assert _cfg(realm, condition["authenticatorConfig"]) == {"condUserRole": role, "negate": "false"}
    assert factor["requirement"] == "REQUIRED"
    ways = {s["authenticator"]: (s["requirement"], _cfg(realm, s["authenticatorConfig"])["default.reference.value"])
            for s in _steps(realm, factor["flowAlias"])}
    assert ways == {"webauthn-authenticator": ("ALTERNATIVE", "hwk"), "auth-otp-form": ("ALTERNATIVE", "otp")}


@pytest.mark.parametrize("where", PARENTS)
def test_the_second_step_is_on_every_way_in(realm, where):
    steps = _steps(realm, PARENTS[where])
    names = [s.get("flowAlias") or s["authenticator"] for s in steps]
    asked = [*(STAFF_STEPS[where].format(r) for r in ("admin", "moderator")), MEMBER_STEPS[where]]
    assert all(steps[names.index(a)]["requirement"] == "CONDITIONAL" for a in asked)
    if where == "reset":  # after the mail, before the new password; nothing here removes or replaces a factor
        assert max(names.index(a) for a in asked) < names.index("reset-password")
        assert names.index("reset-credential-email") < min(names.index(a) for a in asked)
        assert "reset-otp" not in json.dumps(realm["authenticationFlows"])


def test_the_pages_after_sign_in(realm):
    """The list replaces Keycloak's own, so a page that is not in it is never shown."""
    pages = {p["alias"]: p for p in realm["requiredActions"]}
    assert set(pages) == {"VERIFY_EMAIL", "UPDATE_PASSWORD", "CONFIGURE_TOTP", "webauthn-register",
                          "webauthn-register-passwordless", "CONFIGURE_RECOVERY_AUTHN_CODES"}
    assert all(p["enabled"] for p in pages.values())
    assert [a for a, p in pages.items() if p["defaultAction"]] == ["CONFIGURE_TOTP"]
    assert realm["verifyEmail"] is True and pages["VERIFY_EMAIL"]["priority"] < pages["CONFIGURE_TOTP"]["priority"]


def test_authenticator_apps_and_session_lengths(realm):
    otp = {k.removeprefix("otpPolicy"): v for k, v in realm.items() if k.startswith("otpPolicy")}
    # SHA-1, 6 digits, 30 s: what every app supports. One step either way for a slow clock; a code works once.
    assert otp == {"Type": "totp", "Algorithm": "HmacSHA1", "Digits": 6, "Period": 30, "InitialCounter": 0,
                   "LookAheadWindow": 1, "CodeReusable": False}
    assert (realm["ssoSessionIdleTimeout"], realm["ssoSessionMaxLifespan"]) == (30 * 60, 10 * 3600)
    assert (realm["ssoSessionIdleTimeoutRememberMe"], realm["ssoSessionMaxLifespanRememberMe"]) == (7 * 86400, 30 * 86400)


def test_no_client_takes_a_password_directly(realm):
    assert not [c["clientId"] for c in realm["clients"] if c.get("directAccessGrantsEnabled", True) and not c.get("bearerOnly")]


def test_the_installers_bring_a_running_realm_up_to_date():
    shared = (INFRA / "deploy" / "test-server" / "security-realm.sh").read_text()
    assert "keycloak/apply_signin.py --container agora-keycloak-1" in shared
    assert "authentication/flows" not in shared and "otpPolicy" not in shared  # one place for the rules
    assert "security-realm.sh" in (INFRA / "deploy" / "small-server" / "install.sh").read_text()
    assert re.search(r'"\$HERE/install\.sh"', (INFRA / "deploy" / "small-server" / "update.sh").read_text())


def test_the_help_under_the_second_step_leads_to_the_contact_page():
    login = INFRA / "keycloak" / "themes" / "agora" / "login"
    words, footer = (login / "messages" / "messages_en.properties").read_text(), (login / "footer.ftl").read_text()
    used = set(re.findall(r'msg\("(\w+)"\)', footer))
    assert used and all(re.search(rf"^{k}=.+", words, re.MULTILINE) for k in used)
    assert "contactUrl=https://${env.AGORA_HOST_PREFIX:}app.${env.AGORA_DOMAIN:}/contact" in (login / "theme.properties").read_text()
    assert (INFRA.parent / "web" / "src" / "app" / "contact" / "page.tsx").exists()
