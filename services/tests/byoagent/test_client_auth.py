"""Sign-in shapes of real AI apps: metadata documents with one or several authentication methods, signed token
requests, and the redirect addresses desktop editors register."""
from __future__ import annotations

import json
import time
import uuid
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from agora.modules.byoagent import cimd
from agora.modules.byoagent.redirects import redirect_matches, valid_redirect
from tests.byoagent.test_oauth import BASE, MCP, authorize, mcp, pkce
from tests.conftest import auth

HOSTED = "https://ai-app.example/oauth/client.json"
KEYS_URL = "https://ai-app.example/oauth/jwks.json"
CB = "https://ai-app.example/connector/oauth/abc123"
ISSUER = f"{BASE}/v1/byoagent/oauth"
KEY, OTHER_KEY = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())


def jwk(key, kid="k1", alg="ES256"):
    algo = jwt.algorithms.ECAlgorithm if alg.startswith("ES") else jwt.algorithms.RSAAlgorithm
    return {**json.loads(algo.to_jwk(key.public_key())), "kid": kid, "alg": alg, "use": "sig"}


def document(**over):
    return {"client_id": HOSTED, "client_name": "Hosted AI", "redirect_uris": [CB], "jwks_uri": KEYS_URL,
            "token_endpoint_auth_method": "private_key_jwt", "token_endpoint_auth_methods_supported": ["none", "private_key_jwt"], **over}


@pytest.fixture
def web():
    pages = {HOSTED: document(), KEYS_URL: {"keys": [jwk(KEY)]}}
    calls: list[str] = []

    def fetch(url):
        calls.append(url)
        return pages.get(url)

    cimd.set_fetcher(fetch)
    pages["calls"] = calls
    yield pages
    cimd.set_fetcher(None)


def assertion(key=KEY, alg="ES256", kid="k1", **over):
    now = int(time.time())
    claims = {"iss": HOSTED, "sub": HOSTED, "aud": ISSUER, "iat": now, "exp": now + 60, "jti": uuid.uuid4().hex, **over}
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm=alg, headers={"kid": kid})


def signed(token):
    return {"client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer", "client_assertion": token}


def code_for(client, owner):
    verifier, challenge = pkce()
    r = authorize(client, HOSTED, challenge, CB)
    assert r.status_code == 302, r.text
    rid = parse_qs(urlparse(r.headers["location"]).query)["request"][0]
    back = client.post(f"/v1/byoagent/oauth/requests/{rid}/approve", json={}, headers=auth(owner)).json()["redirect_to"]
    return parse_qs(urlparse(back).query)["code"][0], verifier


def exchange(client, code, verifier, extra=None, client_id=HOSTED):
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": CB, "code_verifier": verifier, "resource": MCP, **(extra or {})}
    if client_id:
        form["client_id"] = client_id
    return client.post("/v1/byoagent/oauth/token", data=form)


def test_metadata_says_which_methods_and_algorithms_work(client):
    meta = client.get("/v1/byoagent/oauth/.well-known/oauth-authorization-server").json()
    assert meta["token_endpoint_auth_methods_supported"] == ["none", "private_key_jwt"]
    assert "ES256" in meta["token_endpoint_auth_signing_alg_values_supported"]
    assert not [a for a in meta["token_endpoint_auth_signing_alg_values_supported"] if a.startswith("HS") or a == "none"]


def test_app_that_lists_both_methods_may_use_either(client, make_user, web):
    owner = make_user()
    code, verifier = code_for(client, owner)
    plain = exchange(client, code, verifier)
    assert plain.status_code == 200, plain.text
    code, verifier = code_for(client, owner)
    tok = exchange(client, code, verifier, signed(assertion()), client_id=None)  # the assertion alone names the client
    assert tok.status_code == 200, tok.text
    assert mcp(client, tok.json()["access_token"], "ping").status_code == 200
    again = client.post("/v1/byoagent/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tok.json()["refresh_token"],
                                                          "client_id": HOSTED, **signed(assertion(aud=f"{ISSUER}/token"))})
    assert again.status_code == 200


def test_app_that_only_signs_is_never_treated_as_public(client, make_user, web):
    web[HOSTED] = document(token_endpoint_auth_methods_supported=["private_key_jwt"])
    owner = make_user()
    code, verifier = code_for(client, owner)
    r = exchange(client, code, verifier)
    assert r.status_code == 401 and r.json()["error"] == "invalid_client"
    ok = exchange(client, code, verifier, signed(assertion()))  # the refusal did not use up the code
    assert ok.status_code == 200
    r = client.post("/v1/byoagent/oauth/token", data={"grant_type": "refresh_token", "refresh_token": ok.json()["refresh_token"], "client_id": HOSTED})
    assert r.status_code == 401


@pytest.mark.parametrize("bad", [
    lambda: assertion(key=OTHER_KEY), lambda: assertion(aud="https://elsewhere.example"), lambda: assertion(iss="https://x.example/a"),
    lambda: assertion(sub="https://x.example/a"), lambda: assertion(exp=int(time.time()) - 120), lambda: assertion(exp=int(time.time()) + 90_000),
    lambda: assertion(jti=None), lambda: assertion(kid="unknown"), lambda: "not.a.jwt",
    lambda: jwt.encode({"iss": HOSTED, "sub": HOSTED, "aud": ISSUER, "exp": int(time.time()) + 60, "jti": "x"}, "s" * 40, algorithm="HS256"),
    lambda: jwt.encode({"iss": HOSTED, "sub": HOSTED, "aud": ISSUER, "exp": int(time.time()) + 60, "jti": "x"}, None, algorithm="none"),
])
def test_a_signature_that_is_sent_must_be_right_even_when_none_would_do(client, make_user, web, bad):
    code, verifier = code_for(client, make_user())
    r = exchange(client, code, verifier, signed(bad()))
    assert r.status_code == 401 and r.json()["error"] == "invalid_client", r.text


def test_an_assertion_works_once(client, make_user, web):
    owner = make_user()
    once = assertion()
    code, verifier = code_for(client, owner)
    assert exchange(client, code, verifier, signed(once)).status_code == 200
    code, verifier = code_for(client, owner)
    r = exchange(client, code, verifier, signed(once))
    assert r.status_code == 401 and "already used" in r.json()["error_description"]


def test_short_rsa_keys_are_refused(client, make_user, web):
    weak = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    web[KEYS_URL] = {"keys": [jwk(weak, alg="RS256")]}
    code, verifier = code_for(client, make_user())
    assert exchange(client, code, verifier, signed(assertion(key=weak, alg="RS256"))).status_code == 401


def test_new_key_is_picked_up_and_unknown_keys_do_not_cause_a_fetch_each(client, make_user, web, db):
    from agora.modules.byoagent.models import OAuthClient

    owner = make_user()
    code, verifier = code_for(client, owner)
    assert exchange(client, code, verifier, signed(assertion())).status_code == 200
    web[KEYS_URL] = {"keys": [jwk(OTHER_KEY, "k2")]}
    row = db.query(OAuthClient).filter_by(client_id=HOSTED).one()
    row.jwks_fetched_at = row.fetched_at.replace(year=2020)
    db.commit()
    code, verifier = code_for(client, owner)
    assert exchange(client, code, verifier, signed(assertion(key=OTHER_KEY, kid="k2"))).status_code == 200
    before = web["calls"].count(KEYS_URL)
    for i in range(5):
        code, verifier = code_for(client, owner)
        assert exchange(client, code, verifier, signed(assertion(kid=f"nope{i}"))).status_code == 401
    assert web["calls"].count(KEYS_URL) == before


@pytest.mark.parametrize("over", [{"token_endpoint_auth_method": "client_secret_post", "token_endpoint_auth_methods_supported": ["client_secret_post"]},
                                  {"token_endpoint_auth_methods_supported": None, "jwks_uri": None}])
def test_document_without_a_method_we_can_check_is_refused(client, web, over):
    web[HOSTED] = {k: v for k, v in document(**over).items() if v is not None}
    assert authorize(client, HOSTED, pkce()[1], CB).status_code == 400


def test_cursor_and_vscode_registrations_keep_what_is_usable(client, make_user):
    cursor = ["cursor://anysphere.cursor-mcp/oauth/callback", "https://www.cursor.com/agents/mcp/oauth/callback", "http://localhost:8787/callback"]
    r = client.post("/v1/byoagent/oauth/register", json={"client_name": "Cursor", "redirect_uris": [*cursor, "evil://x/cb"], "application_type": "native",
                                                          "grant_types": ["authorization_code", "refresh_token", "implicit"]})
    assert r.status_code == 201 and r.json()["redirect_uris"] == cursor and r.json()["token_endpoint_auth_method"] == "none"
    cid = r.json()["client_id"]
    a = authorize(client, cid, pkce()[1], cursor[0])
    assert a.status_code == 302
    rid = parse_qs(urlparse(a.headers["location"]).query)["request"][0]
    owner = make_user()
    seen = client.get(f"/v1/byoagent/oauth/requests/{rid}", headers=auth(owner)).json()
    assert seen["native_app"] and "local_app" in {w["code"] for w in seen["warnings"]}
    back = client.post(f"/v1/byoagent/oauth/requests/{rid}/approve", json={}, headers=auth(owner)).json()["redirect_to"]
    assert back.startswith(cursor[0] + "?code=")
    code_uris = ["https://vscode.dev/redirect", "https://insiders.vscode.dev/redirect", "http://127.0.0.1/", "http://127.0.0.1:33418/"]
    r = client.post("/v1/byoagent/oauth/register", json={"client_name": "Visual Studio Code", "redirect_uris": code_uris})
    assert r.status_code == 201 and r.json()["redirect_uris"] == code_uris
    assert client.post("/v1/byoagent/oauth/register", json={"redirect_uris": ["evil://x/cb"]}).json()["error"] == "invalid_redirect_uri"


@pytest.mark.parametrize("uri", ["javascript://anysphere.cursor-mcp/%0aalert(1)", "data:text/html,x", "cursor://evil.host/cb", "cursor://anysphere.cursor-mcp",
                                 "vscode://notanextension/cb", "http://10.0.0.1/cb", "https://u:p@ok.example/cb", "https://ok.example/cb#f",
                                 "https://ok.example\\@evil.example/", "https://ok.example/\ncb", "file:///etc/passwd", "https:///nohost"])
def test_redirects_that_are_never_accepted(uri):
    assert not valid_redirect(uri)


def test_private_use_links_match_exactly():
    reg = ["cursor://anysphere.cursor-mcp/oauth/callback"]
    assert redirect_matches(reg, reg[0]) and not redirect_matches(reg, reg[0] + "/x") and not redirect_matches(reg, "cursor://anysphere.cursor-mcp:1/oauth/callback")
