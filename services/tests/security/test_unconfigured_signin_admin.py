"""Production without the sign-in server's admin settings: nothing may claim that a member was signed out or that their
sign-in account was deleted. The queued work fails, so it is retried and shows up for staff."""
from __future__ import annotations

import pytest

from agora.core.config import get_settings
from agora.modules.security import keycloak, signout


@pytest.fixture(autouse=True)
def _env_selected(monkeypatch):
    monkeypatch.delenv("AGORA_KEYCLOAK_ADMIN_URL", raising=False)
    keycloak.set_admin(None)
    yield
    keycloak.set_admin(None)


def test_production_never_uses_the_stand_in(monkeypatch):
    monkeypatch.setattr(get_settings(), "env", "production")
    admin = keycloak.get_admin()
    for call in (lambda: admin.logout_all("s"), lambda: admin.delete_user("s"), lambda: admin.list_sessions("s"),
                 lambda: admin.set_realm_role("s", "member", True)):
        with pytest.raises(keycloak.KeycloakUnavailable):
            call()


def test_sign_out_everywhere_still_ends_what_agora_holds(db, make_user, monkeypatch):
    user = make_user("Ada", keycloak_sub="sub-ada")
    monkeypatch.setattr(get_settings(), "env", "production")
    out = signout.sign_out_everywhere(db, user.id, user.keycloak_sub)
    assert out["ended"] is None and out["sign_in"] == "queued"  # the session count is unknown, not invented


def test_development_keeps_the_stand_in():
    assert isinstance(keycloak.get_admin(), keycloak.FakeKeycloakAdmin)
