"""Google sign-in: the rules in the realm file, and the script the owner runs. The pages themselves are tested against a
real Keycloak in tests/live/test_google_signin_live.py."""
from __future__ import annotations

import io
import json
import stat
import sys
import urllib.error
from pathlib import Path

import pytest

KEYCLOAK = Path(__file__).resolve().parents[3] / "infra" / "keycloak"
REALM = json.loads((KEYCLOAK / "agora-realm.json").read_text())
FLOWS = {f["alias"]: f for f in REALM["authenticationFlows"]}
CONFIGS = {c["alias"]: c["config"] for c in REALM["authenticatorConfig"]}
CID, SECRET = "1234567890-abc123.apps.googleusercontent.com", "GOCSPX-" + "x" * 24


@pytest.fixture
def script(monkeypatch):
    monkeypatch.syspath_prepend(str(KEYCLOAK))
    import google_signin

    yield google_signin
    for name in ("google_signin", "apply_signin"):
        sys.modules.pop(name, None)


def steps(alias: str) -> list[dict]:
    """Every step of a flow and of the flows inside it."""
    out = []
    for e in FLOWS[alias]["authenticationExecutions"]:
        out += [e, *(steps(e["flowAlias"]) if e.get("flowAlias") else [])]
    return out


# ---- the realm file -------------------------------------------------------------------------------------------------------
def test_google_is_asked_for_little_and_trusted_with_little():
    google = next(p for p in REALM["identityProviders"] if p["alias"] == "google")
    c = google["config"]
    assert set(c["defaultScope"].split()) == {"openid", "profile", "email"} and c["pkceMethod"] == "S256"
    assert c.get("offlineAccess", "false") == "false" and not google["storeToken"] and not google["trustEmail"]
    assert c["clientId"].startswith("${GOOGLE_CLIENT_ID") and c["clientSecret"].startswith("${GOOGLE_CLIENT_SECRET")


def test_an_outside_account_opens_an_existing_one_only_by_signing_in_to_it():
    for p in REALM["identityProviders"]:
        assert p["firstBrokerLoginFlowAlias"] == "agora-first-broker", p["alias"]
    used = [e.get("authenticator") for e in steps("agora-first-broker")]
    # A mailed link, or linking by itself on the same address, would let a borrowed address take an account over.
    assert not {"idp-email-verification", "idp-auto-link", "idp-detect-existing-broker-user"} & set(used)
    assert used.index("idp-username-password-form") > used.index("idp-confirm-link")
    second = steps("agora-first-broker second step")
    assert {"auth-otp-form", "webauthn-authenticator"} <= {e.get("authenticator") for e in second}


def test_the_username_is_chosen_and_never_the_google_address():
    review = next(e for e in steps("agora-first-broker") if e.get("authenticator") == "idp-review-profile")
    assert review["requirement"] == "REQUIRED" and CONFIGS[review["authenticatorConfig"]]["update.profile.on.first.login"] == "on"
    assert any(m["identityProviderAlias"] == "google" and m["identityProviderMapper"] == "oidc-username-idp-mapper"
               for m in REALM["identityProviderMappers"])


def test_members_give_their_second_step_after_google():
    step = {e.get("authenticator") for e in steps("agora-post-broker-member-step")}
    assert {"auth-otp-form", "webauthn-authenticator"} <= step
    assert any(e.get("flowAlias") == "agora-post-broker-member-step" for e in steps("agora-post-broker"))


def test_the_pages_and_events_it_needs_are_on():
    on = {a["alias"] for a in REALM["requiredActions"] if a["enabled"]}
    assert {"VERIFY_EMAIL", "idp_link", "CONFIGURE_TOTP"} <= on
    assert "FEDERATED_IDENTITY_LINK" in REALM["enabledEventTypes"]


# ---- the script --------------------------------------------------------------------------------------------------------------
def test_settings_are_replaced_in_place_and_stay_private(script, tmp_path):
    env = tmp_path / ".env"
    env.write_text("# note\nDOMAIN=example.org\nGOOGLE_CLIENT_ID=PLACEHOLDER\nX=a=b\n")
    env.chmod(0o644)
    script.write_env(env, {"GOOGLE_CLIENT_ID": CID, "GOOGLE_SIGNIN": "1"})
    assert env.read_text() == f"# note\nDOMAIN=example.org\nGOOGLE_CLIENT_ID={CID}\nX=a=b\nGOOGLE_SIGNIN=1\n"
    assert stat.S_IMODE(env.stat().st_mode) == 0o600 and [p.name for p in tmp_path.iterdir()] == [".env"]


def test_the_redirect_address_follows_the_servers_names(script):
    assert script.redirect_uri({"DOMAIN": "example.org"}, "agora") == "https://id.example.org/realms/agora/broker/google/endpoint"
    assert script.redirect_uri({"DOMAIN": "example.org", "AGORA_HOST_PREFIX": "agora-"}, "agora").startswith("https://agora-id.example.org/")


@pytest.mark.parametrize("typed, ok", [(f"{CID}\n{SECRET}\n", True), (f"  {CID} \n {SECRET}\n", True), (f"{SECRET}\n{CID}\n", False),
                                       (f"{CID}\nshort\n", False), ("\n\n", False)])
def test_what_is_typed_is_checked_and_never_repeated(script, monkeypatch, capsys, typed, ok):
    monkeypatch.setattr("sys.stdin", io.StringIO(typed))
    if ok:
        assert script.ask({}) == (CID, SECRET)
    else:
        with pytest.raises(SystemExit) as e:
            script.ask({})
        assert "Nothing was changed" in str(e.value) and SECRET not in str(e.value)
    assert SECRET not in capsys.readouterr().out


def test_enter_keeps_what_is_set_but_not_the_secret_of_another_client(script, monkeypatch):
    have = {"GOOGLE_CLIENT_ID": CID, "GOOGLE_CLIENT_SECRET": SECRET}
    monkeypatch.setattr("sys.stdin", io.StringIO("\n\n"))
    assert script.ask(have) == (CID, SECRET)
    monkeypatch.setattr("sys.stdin", io.StringIO(f"9{CID}\n\n"))
    with pytest.raises(SystemExit):
        script.ask(have)


@pytest.mark.parametrize("answer, known", [({"error": "invalid_client"}, False), ({"error": "invalid_grant"}, True),
                                           ({"error": "redirect_uri_mismatch"}, True), ("not json", None), (OSError("no network"), None)])
def test_google_is_asked_whether_it_knows_the_client(script, monkeypatch, answer, known):
    def ask(url, form, timeout):
        assert url == script.TOKEN_URL
        if isinstance(answer, OSError):
            raise answer
        body = answer if isinstance(answer, str) else json.dumps(answer)
        raise urllib.error.HTTPError(url, 400, "no", {}, io.BytesIO(body.encode()))

    monkeypatch.setattr(script.urllib.request, "urlopen", ask)
    assert script.google_knows(CID, SECRET, "https://id.example.org/x") is known
