"""Google as a way to sign in: shown and disconnected in Settings, Security; every new connection is announced."""
import time

import httpx
import pytest
from sqlalchemy import select

from agora.core.models import EventLog
from agora.modules.security import keycloak, service
from tests.conftest import auth

URL = "/v1/security/connections/google"


@pytest.fixture
def kc():
    fake = keycloak.FakeKeycloakAdmin(seed=False)
    keycloak.set_admin(fake)
    yield fake
    keycloak.set_admin(None)


@pytest.fixture
def member(make_user, kc):
    kc.connections["sub-ada"] = {"google": "ada@example.com"}
    kc.credentials["sub-ada"] = [{"type": "password", "created": 1}, {"type": "otp", "created": 1}]
    return make_user("Ada", keycloak_sub="sub-ada", age_checked=True)


def notices(db) -> int:
    return len([e for e in db.execute(select(EventLog).where(EventLog.type == "notify")).scalars()
                if e.payload.get("kind") == "security.credential_changed"])


def long_ago(member) -> dict[str, str]:
    head = auth(member)["Authorization"]
    return {"Authorization": f"{head}::at={int(time.time()) - 3600}"}


def test_overview_shows_the_google_account_to_its_owner(client, kc, member, make_user):
    o = client.get("/v1/security/overview", headers=auth(member)).json()
    assert o["google"] is True and o["google_account"] == "ada@example.com"
    bob = make_user("Bob", keycloak_sub="sub-bob", age_checked=True)
    o = client.get("/v1/security/overview", headers=auth(bob)).json()
    assert o["google"] is False and o["google_account"] is None


def test_connecting_is_keycloaks_own_step(client, member):
    body = client.get("/v1/security/setup/google", headers=auth(member)).json()
    assert body["action"] == "idp_link:google" and "kc_action=idp_link%3Agoogle" in body["url"]


def test_disconnect_removes_it_and_tells_the_member(client, db, kc, member):
    assert client.delete(URL, headers=auth(member)).json() == {"disconnected": True}
    assert kc.connections["sub-ada"] == {} and notices(db) == 1
    assert client.delete(URL, headers=auth(member)).status_code == 404


def test_disconnect_needs_a_fresh_sign_in(client, kc, member):
    r = client.delete(URL, headers=long_ago(member))
    assert r.status_code == 401 and r.json()["detail"]["code"] == "reauth_required"
    assert kc.connections["sub-ada"]


@pytest.mark.parametrize("left, status", [([], 409), (["otp", "recovery-authn-codes", "webauthn"], 409), (["password"], 200),
                                          (["webauthn-passwordless"], 200)])
def test_the_only_way_in_is_never_taken_away(client, kc, member, left, status):
    kc.credentials["sub-ada"] = [{"type": t, "created": 1} for t in left]
    assert client.delete(URL, headers=auth(member)).status_code == status
    assert bool(kc.connections["sub-ada"]) is (status == 409)


def test_agents_cannot_disconnect(client, kc, make_user):
    bot = make_user("Bot", is_agent=True, age_checked=True)
    assert client.delete(URL, headers=auth(bot)).status_code == 403


@pytest.mark.parametrize("etype", sorted(service.LINK_EVENTS))
def test_a_new_connection_is_announced(db, member, etype):
    assert etype in keycloak.EVENT_TYPES
    service.credential_changed(db, {"user_id": member.id, "type": etype})
    assert notices(db) == 1


def test_the_admin_calls():
    seen = []

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 60})
        seen.append((request.method, request.url.path))
        if request.method == "GET":
            return httpx.Response(200, json=[{"identityProvider": "google", "userId": "1", "userName": "a@example.com"}])
        return httpx.Response(204)

    admin = keycloak.KeycloakAdmin("http://kc", "agora", "c", "s", transport=httpx.MockTransport(answer))
    assert admin.list_connections("u1") == {"google": "a@example.com"}
    admin.remove_connection("u1", "google")
    path = "/admin/realms/agora/users/u1/federated-identity"
    assert seen == [("GET", path), ("DELETE", f"{path}/google")]
