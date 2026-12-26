"""Other modules the registry can use but does not need. Each may be missing, switched off or failing."""
from __future__ import annotations

from sqlalchemy.orm import Session

from agora.core.release_gate import FeatureUnavailable

OFF = (ImportError, FeatureUnavailable)


def seal_hash(db: Session, owner_id: str, sha256: str, kind: str, meta: dict) -> str | None:
    try:
        from agora.modules.seal import api as seal_api

        return seal_api.seal_hash(db, owner_id, sha256, kind, meta)["seal_id"]
    except OFF:
        return None


def get_seal(db: Session, seal_id: str | None) -> dict | None:
    if not seal_id:
        return None
    try:
        from agora.modules.seal import api as seal_api

        return seal_api.get_seal(db, seal_id)
    except OFF:
        return None


def proof(db: Session, seal_id: str | None) -> dict | None:
    if not seal_id:
        return None
    try:
        from agora.modules.seal import api as seal_api

        return seal_api.proof_bundle(db, seal_id)
    except OFF:
        return None


def ledger_entries(db: Session, kind: str, subject_id: str) -> list[dict]:
    try:
        from agora.modules.ledger import api as ledger_api

        return ledger_api.contributions_for(db, kind, subject_id)
    except Exception:  # noqa: BLE001 - ledger off or failing: the item is still valid
        return []


def open_dispute(db: Session, user_id: str, title_id: str, parties: list[str], statement: str, group_id: str | None) -> str | None:
    try:
        from agora.modules.governance import api as gov_api

        return gov_api.open_dispute(db, user_id, "ipregistry_title", title_id, parties, statement[:4000], group_id)["id"]
    except OFF:
        return None


def may_name(db: Session, by: str, user_id: str) -> bool:
    """May `by` put this member's name on an item? Not across a block, and only accounts others may reach."""
    from agora.modules.moderation import api as moderation

    return moderation.may_reach(db, by, user_id)


def hidden_owner(db: Session, owner_id: str, viewer_id: str | None) -> bool:
    """Public items of a blocked (either way), banned, paused or deleted member are not shown."""
    from agora.modules.moderation import api as moderation

    if owner_id == viewer_id:
        return False
    return not moderation.is_reachable(db, owner_id) or (viewer_id is not None and moderation.is_blocked(db, owner_id, viewer_id))


def check_public_text(*texts: str | None) -> None:
    from agora.modules.moderation import api as moderation

    ok, _reasons = moderation.check_text("\n".join(t for t in texts if t))
    if not ok:
        raise ValueError("this text cannot be shown publicly; please rephrase the title, description or terms")


