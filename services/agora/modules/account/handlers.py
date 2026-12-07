from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.events import subscribe
from agora.core.models import User

from . import erasure, service


@subscribe("user.created")
def on_user_created(db: Session, payload: dict[str, Any]) -> None:
    """No network here: this runs inside the first request's auth dependency (audit H2)."""
    service.enqueue_provisioning(db, payload["user_id"])


@sideeffects.handler(service.PROVISION_KIND)
def _provision(db: Session, payload: dict[str, Any]) -> None:
    service.provision_user(db, payload["user_id"])  # never raises; failures stay on the row for retry_failed


@sideeffects.handler(erasure.NETWORK_KIND)
def _erasure_step(db: Session, payload: dict[str, Any]) -> None:
    erasure.run_network_step(db, payload)


@subscribe("user.banned")
def on_user_banned(db: Session, payload: dict[str, Any]) -> None:
    """The one safety layer: whoever publishes user.banned, it applies on Zulip and Mastodon."""
    user = db.get(User, payload["user_id"])
    if user is not None:
        if user.status == "active":
            user.status = "banned"
        service.deactivate_everywhere(db, user)


@subscribe("user.unbanned")
def on_user_unbanned(db: Session, payload: dict[str, Any]) -> None:
    user = db.get(User, payload["user_id"])
    if user is not None:
        service.reactivate_everywhere(db, user)


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    """Account's own data only. The chat, feed and Keycloak accounts are erased by erasure.py's outbox steps."""
    from .feedlink import forget_user
    from .lifecycle import forget

    forget_user(db, payload["user_id"])
    forget(db, payload["user_id"])
