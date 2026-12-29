"""Google sign-in against a real Keycloak and a stand-in for Google (google_standin.py says what that does not cover).
Run it with `AGORA_LIVE_GOOGLE=1 pytest tests/live/test_google_signin_live.py` where Docker runs and port 443 of Docker's own address
is free (as root). Each test runs twice: with the realm as a new server imports it, and as `google_signin.py on` leaves a
realm that was set up before it."""
from __future__ import annotations

import copy
import json
import os
import re
import secrets
import shutil

import jwt
import pytest

from agora.core import auth as core_auth
from agora.core.config import get_settings
from agora.modules.security.keycloak import KeycloakAdmin
from agora.modules.security.service import LINK_EVENTS

from .google_standin import CLIENT, KEYCLOAK, SECRET, Member, Person, Stack, set_up_app
from .signin_browser import Browser

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_LIVE_GOOGLE") or not shutil.which("docker"),
                                reason="needs AGORA_LIVE_GOOGLE=1 and Docker")
TYPED = f"{CLIENT}\n{SECRET}\n"


def earlier(realm: dict) -> dict:
    """The realm as the file described it before Google sign-in was finished (public main on 2026-12-27)."""
    r = copy.deepcopy(realm)
    new = {f["alias"] for f in r["authenticationFlows"] if f["alias"].startswith("agora-first-broker")} | {"agora-post-broker-member-step"}
    r["authenticationFlows"] = [f for f in r["authenticationFlows"] if f["alias"] not in new]
    post = next(f for f in r["authenticationFlows"] if f["alias"] == "agora-post-broker")
    post["authenticationExecutions"] = [e for e in post["authenticationExecutions"] if e.get("flowAlias", "") not in new
                                        and e.get("authenticator") != "allow-access-authenticator"]
    used = {e.get("authenticatorConfig") for f in r["authenticationFlows"] for e in f["authenticationExecutions"]}
    r["authenticatorConfig"] = [c for c in r["authenticatorConfig"] if c["alias"] in used]
    r["enabledEventTypes"].remove("FEDERATED_IDENTITY_LINK")
    r["requiredActions"] = [a for a in r["requiredActions"] if a["alias"] not in ("VERIFY_EMAIL", "idp_link")]
    r["identityProviderMappers"] = [m for m in r["identityProviderMappers"] if m["identityProviderAlias"] != "google"]
    for p in r["identityProviders"]:
        p["firstBrokerLoginFlowAlias"] = "first broker login"
        p["enabled"] = p["alias"] != "google"
        for k in ("pkceEnabled", "pkceMethod", "prompt"):
            p["config"].pop(k, None)
    return r


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    s = Stack(tmp_path_factory.mktemp("google"))
    try:
        s.wait()
        yield s
    finally:
        s.close()


@pytest.fixture(scope="module", params=["new server", "running server"])
def kc(stack, request) -> Stack:
    file = json.loads((KEYCLOAK / "agora-realm.json").read_text())
    stack.import_realm(file if request.param == "new server" else earlier(file))
    done = stack.script("on", TYPED)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "Google recognises the client" in done.stdout and SECRET not in done.stdout + done.stderr
    # Take the next 30-second code as well, so that a test which needs two codes does not wait for the clock.
    now = stack.admin("GET", "")
    stack.admin("PUT", "", {k: v for k, v in now.items() if k.startswith("otpPolicy")} | {"otpPolicyLookAheadWindow": 1})
    return stack


def newcomer() -> Person:
    return Person(f"g{secrets.token_hex(5)}@example.com")


def confirm_email(kc: Stack, b: Browser, email: str) -> Browser:
    assert "verify your email" in b.text.lower(), b.text
    return b.go(kc.inbox.link(email))


def join(kc: Stack, p: Person) -> tuple[Member, Browser]:
    """First sign-in with Google up to the app, by someone new."""
    b = kc.with_google(p)
    assert b.where == "profile", b.text
    m = Member("", "u" + secrets.token_hex(5), p.email, "")
    b.send({"username": m.name, "email": p.email, "firstName": p.given, "lastName": p.family}, "kc-idp-review-profile-form")
    b = set_up_app(m, confirm_email(kc, b, p.email))
    assert b.where == "app", b.text
    m.id = kc.found(p.email)["id"]
    return m, b


# ---- the button and what Google is asked ----------------------------------------------------------------------------------
def test_google_is_asked_for_name_and_email_only(kc):
    kc.with_google(None)
    asked = kc.google.asked[-1]
    assert set(asked["scope"].split()) == {"openid", "profile", "email"}
    assert asked["client_id"] == CLIENT and asked["prompt"] == "select_account" and "access_type" not in asked
    assert asked["code_challenge_method"] == "S256" and asked["nonce"] and asked["state"]
    assert asked["redirect_uri"] == f"{kc.base}/realms/agora/broker/google/endpoint"


def test_cancelling_at_google_leads_back_to_the_sign_in_page(kc):
    b = kc.with_google(None)
    assert b.where == "sign-in", b.text


# ---- someone new ------------------------------------------------------------------------------------------------------------
def test_someone_new_chooses_a_username_confirms_the_address_and_sets_up_the_second_step(kc):
    p = newcomer()
    b = kc.with_google(p)
    assert b.where == "profile", b.text
    assert re.search(r'name="username"[^>]*value=""', b.page) and p.email in b.page  # never the address as a handle
    assert kc.found(p.email) is None  # nothing is kept before they go on
    m, b = join(kc, p)
    claims = jwt.decode(kc.token(b)["access_token"], options={"verify_signature": False})
    assert claims["preferred_username"] == m.name and claims["email"] == p.email and claims["email_verified"] is True
    assert "picture" not in claims and p.sub not in json.dumps(claims)
    assert kc.linked(m.id) == ["google"]
    # Next time: Google, then the code from the app. No password, no questions.
    b = kc.with_google(p)
    assert b.where == "otp", b.text
    assert b.send({"otp": m.app.code()}, "kc-otp-login-form").where == "app", b.text


def test_the_second_step_after_google_cannot_be_skipped_or_guessed(kc):
    p = newcomer()
    join(kc, p)
    b = kc.with_google(p)
    assert b.send({"otp": "000000"}, "kc-otp-login-form").where == "otp"
    assert kc.open(b).where != "app"


def test_a_username_is_needed_and_a_taken_one_is_refused(kc):
    p, other = newcomer(), kc.member()
    b = kc.with_google(p)
    b.send({"username": "", "email": p.email, "firstName": "G", "lastName": "H"}, "kc-idp-review-profile-form")
    assert b.where == "profile", b.text
    b.send({"username": other.name, "email": p.email, "firstName": "G", "lastName": "H"}, "kc-idp-review-profile-form")
    assert "already exists. If it is yours, connect it" in b.text, b.text
    b.send({"submitAction": "updateProfile"}, "kc-register-form")
    assert b.where == "profile", b.text
    assert kc.found(p.email) is None and kc.linked(other.id) == []


def test_a_changed_address_has_to_be_confirmed_by_mail(kc):
    p, elsewhere = newcomer(), f"e{secrets.token_hex(5)}@example.org"
    b = kc.with_google(p)
    b.send({"username": "u" + secrets.token_hex(5), "email": elsewhere, "firstName": "G", "lastName": "H"},
           "kc-idp-review-profile-form")
    assert "verify your email" in b.text.lower(), b.text
    assert kc.found(elsewhere)["emailVerified"] is False


# ---- an account with the same address already exists -----------------------------------------------------------------------
def to_password_page(kc: Stack, p: Person) -> Browser:
    b = kc.with_google(p)
    if b.where == "profile":
        b.send({"username": "u" + secrets.token_hex(5), "email": p.email, "firstName": "G", "lastName": "H"},
               "kc-idp-review-profile-form")
    assert "already exists" in b.text, b.text
    return b.send({"submitAction": "linkAccount"}, "kc-register-form")


@pytest.mark.parametrize("verified", [True, False])
def test_the_same_address_alone_connects_nothing(kc, verified):
    """Neither way round: a Google account that names a member's address, nor an account someone else made in advance
    with the address of a Google user. No mail link either."""
    m = kc.member(verified=verified)
    mails = kc.inbox.count(m.email)
    b = to_password_page(kc, Person(m.email))
    assert b.where == "sign-in" and kc.linked(m.id) == [], b.text
    b.send({"password": "not-the-password"}, "kc-form-login")
    assert b.where == "sign-in" and kc.linked(m.id) == []
    assert b.another_way() == {} and kc.inbox.count(m.email) == mails


def test_password_connects_the_account_and_then_google_is_enough(kc):
    m = kc.member()
    p = Person(m.email)
    b = to_password_page(kc, p).send({"password": m.password}, "kc-form-login")
    assert b.where == "app", b.text
    assert kc.linked(m.id) == ["google"] and kc.found(m.email)["username"] == m.name
    assert kc.with_google(p).where == "app"


def test_connecting_needs_the_second_step_and_asks_for_it_once(kc):
    m = kc.member(app=True)
    b = to_password_page(kc, Person(m.email)).send({"password": m.password}, "kc-form-login")
    assert b.where == "otp" and kc.linked(m.id) == [], b.text  # a stolen password alone connects nothing
    b.send({"otp": m.app.code()}, "kc-otp-login-form")
    assert b.where == "app" and kc.linked(m.id) == ["google"], b.text


# ---- connecting from Settings ------------------------------------------------------------------------------------------------
def connect(kc: Stack, b: Browser) -> Browser:
    """"Connect Google" in Settings: Agora asks first, then Google."""
    kc.open(b, kc_action="idp_link:google")
    assert "google" in b.text.lower() and b.where != "app", b.text
    return b.send({"continue": ""})


def test_a_signed_in_member_connects_google_with_another_address(kc):
    m, p = kc.member(), newcomer()
    b = kc.open().send({"username": m.name, "password": m.password}, "kc-form-login")
    assert b.where == "app", b.text
    kc.google.person = p
    connect(kc, b)
    assert b.where == "app" and "kc_action_status=success" in b.url, b.text + b.url
    assert kc.linked(m.id) == ["google"] and kc.found(p.email) is None
    b = kc.with_google(p)
    assert b.where == "app" and jwt.decode(kc.token(b)["access_token"], options={"verify_signature": False})["sub"] == m.id


def test_agora_sees_announces_and_removes_the_connection(kc):
    """The security module's own admin client, with the account and rights a server gives it."""
    m, p = kc.member(), newcomer()
    b = kc.open().send({"username": m.name, "password": m.password}, "kc-form-login")
    kc.google.person = p
    connect(kc, b)
    announced = [e["type"] for e in kc.admin("GET", f"/events?user={m.id}") if e["type"] in LINK_EVENTS]
    assert len(announced) == 1, kc.admin("GET", f"/events?user={m.id}")
    new, _ = join(kc, newcomer())  # nothing to announce to someone who has just joined with Google
    assert not [e for e in kc.admin("GET", f"/events?user={new.id}") if e["type"] in LINK_EVENTS]
    secret = secrets.token_hex(16)
    app = kc.admin("GET", "/clients?clientId=agora-security")[0]
    kc.admin("PUT", f"/clients/{app['id']}", app | {"secret": secret})
    agora = KeycloakAdmin(kc.base, "agora", "agora-security", secret)
    assert agora.list_connections(m.id) == {"google": p.email}
    agora.remove_connection(m.id, "google")
    assert agora.list_connections(m.id) == {} and kc.linked(m.id) == []


def test_a_google_account_belongs_to_one_member(kc):
    first, second, p = kc.member(), kc.member(), newcomer()
    for m in (first, second):
        b = kc.open().send({"username": m.name, "password": m.password}, "kc-form-login")
        kc.google.person = p
        connect(kc, b)
    assert kc.linked(first.id) == ["google"] and kc.linked(second.id) == []


# ---- staff, chat and feed, the Agora API --------------------------------------------------------------------------------------
def test_staff_still_need_their_second_step(kc):
    p = newcomer()
    m = kc.member(app=True, role="moderator")
    kc.admin("POST", f"/users/{m.id}/federated-identity/google", {"userId": p.sub, "userName": p.email})
    b = kc.with_google(p)
    assert b.where == "otp", b.text
    b.send({"otp": m.app.code()}, "kc-otp-login-form")
    assert "otp" in jwt.decode(kc.token(b)["access_token"], options={"verify_signature": False})["amr"]


def test_chat_and_feed_stay_closed_until_agora_lets_them_in(kc):
    p, m = newcomer(), kc.member()
    kc.admin("POST", f"/users/{m.id}/federated-identity/google", {"userId": p.sub, "userName": p.email})
    assert kc.with_google(p, client="zulip").where == "error"
    kc.admin("POST", f"/users/{m.id}/role-mappings/realm", [kc.admin("GET", "/roles/agora-member")])
    assert kc.with_google(p, client="zulip").where == "app"


def test_the_age_check_still_stands_in_front_of_everything(kc, client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "oidc_issuer", f"{kc.base}/realms/agora")
    monkeypatch.setattr(s, "oidc_jwks_url", None)
    monkeypatch.setattr(s, "dev_auth", False)
    core_auth._jwks_client.cache_clear()
    try:
        _, b = join(kc, newcomer())
        head = {"Authorization": f"Bearer {kc.token(b)['access_token']}"}
        me = client.get("/v1/account/me", headers=head)
        assert me.status_code == 200 and me.json().get("age_checked", False) is False, me.text
        refused = client.get("/v1/security/overview", headers=head)
        assert refused.status_code == 403 and "age check" in refused.json()["detail"]
    finally:
        core_auth._jwks_client.cache_clear()


# ---- the script ----------------------------------------------------------------------------------------------------------------
def test_script_off_status_and_on_again(kc):
    m, p = kc.member(), newcomer()
    kc.admin("POST", f"/users/{m.id}/federated-identity/google", {"userId": p.sub, "userName": p.email})
    assert "ON" in kc.script("status").stdout
    assert "https://agora-id.example.org/realms/agora/broker/google/endpoint" in kc.script("status").stdout
    assert kc.script("off").returncode == 0
    assert "broker/google" not in kc.open().page and "OFF" in kc.script("status").stdout
    assert "GOOGLE_SIGNIN=0" in kc.env_file.read_text()
    done = kc.script("on", "\n\n")  # Enter, Enter: keeps the client that is set
    assert done.returncode == 0, done.stdout + done.stderr
    env = kc.env_file.read_text()
    assert "GOOGLE_SIGNIN=1" in env and f"GOOGLE_CLIENT_SECRET={SECRET}" in env and "OTHER=kept=as is" in env
    assert kc.env_file.stat().st_mode & 0o777 == 0o600
    assert kc.with_google(p).where == "app"  # the secret the service has still works, and so does the connection
    rules = [line for line in done.stdout.splitlines() if line.startswith("  set:")]
    assert rules == ["  set: Google client and settings", "  set: Google sign-in on"]


def test_script_changes_nothing_when_the_client_is_wrong(kc):
    before, env = kc.admin("GET", "/identity-provider/instances/google"), kc.env_file.read_text()
    for typed in (f"{CLIENT}\nwrong-secret-0123456789\n", "someone@example.com\nx\n", f"{CLIENT}\n\n" if "PLACE" in env else "nonsense\n"):
        done = kc.script("on", typed)
        assert done.returncode != 0 and "Nothing was changed" in done.stderr, done.stdout + done.stderr
    assert kc.admin("GET", "/identity-provider/instances/google") == before and kc.env_file.read_text() == env
