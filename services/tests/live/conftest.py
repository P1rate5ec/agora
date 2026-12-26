"""One Keycloak for the sign-in tests, with the realm as imported and as brought up to date (signin_stack.py)."""
from __future__ import annotations

import json

import pytest

from .signin_stack import OLD_APP, REALM_FILE, Stack, app_settings, earlier, set_up_app


@pytest.fixture(scope="session")
def stack():
    s = Stack()
    try:
        s.wait()
        yield s
    finally:
        s.close()


@pytest.fixture(scope="session", params=["imported", "brought-up-to-date"])
def kc(stack, request) -> Stack:
    file = json.loads(REALM_FILE.read_text())
    if request.param == "imported":
        stack.import_realm(file)
        return stack
    stack.import_realm(earlier(file))
    m = OLD_APP["member"] = stack.member(setup=True)
    set_up_app(m, stack.sign_in(m))
    assert app_settings(stack, m)["algorithm"] == "HmacSHA256"
    assert stack.apply("--check").returncode == 1
    assert app_settings(stack, m)["algorithm"] == "HmacSHA256"
    before = stack.admin("GET", "")
    done = stack.apply()
    assert done.returncode == 0, done.stdout + done.stderr
    after = stack.admin("GET", "")
    assert {k for k in before | after if before.get(k) != after.get(k)} == {
        "otpPolicyAlgorithm", "otpPolicyLookAheadWindow", "otpSupportedApplications",  # the last follows from the first
        "ssoSessionIdleTimeoutRememberMe", "ssoSessionMaxLifespanRememberMe"}
    return stack
