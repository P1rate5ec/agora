"""Outside accounts that sign a member in (Google): shown, and disconnected again, in Settings, Security. Connecting is
Keycloak's own step (`GET /setup/google`), so that Agora never handles the outside account's sign-in itself."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import Conflict, NotFound
from agora.core.notify import notify

from . import keycloak, service

GOOGLE = "google"
# Another way in: without one of these, taking Google away would lock the member out.
WAYS_IN = ("password", "webauthn-passwordless")


def google_status(db: Session, user_id: str) -> dict[str, Any]:
    """`google_account` is the address of the Google account, for the member's own eyes only."""
    sub = service.sub_of(db, user_id)
    linked = keycloak.get_admin().list_connections(sub) if sub else {}
    return {"google": GOOGLE in linked, "google_account": linked.get(GOOGLE) or None}


def disconnect_google(db: Session, user_id: str) -> None:
    sub = service.sub_of(db, user_id)
    admin = keycloak.get_admin()
    if not sub or GOOGLE not in admin.list_connections(sub):
        raise NotFound("Google is not connected")
    if not any(c["type"] in WAYS_IN for c in admin.list_credentials(sub)):
        raise Conflict("Set a password first. Google is your only way to sign in right now.")
    admin.remove_connection(sub, GOOGLE)
    # Keycloak records no event for a change made through its admin API, so the notice is sent from here.
    notify(db, user_id, "security.credential_changed", "Google was disconnected",
           "You can no longer sign in to your Agora account with Google. If this wasn't you, change your password and "
           "choose \"Sign out everywhere\" in Settings, Security.", {"link": service.SECURITY_LINK})
