"""Timestamp a content commitment with the seal module, without ever losing the member's entry over it."""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from agora.core.release_gate import FeatureUnavailable

log = logging.getLogger("agora.vault")


def seal_commitment(db: Session, owner_id: str, commitment: str, kind: str, meta: dict) -> str | None:
    """The seal id, or None when the seal module is missing, off or failing: the content is kept and the
    `seal_pending` job seals it later (the proof then honestly shows that later time)."""
    try:
        from agora.modules.seal import api as seal_api

        with db.begin_nested():
            return seal_api.seal_hash(db, owner_id, commitment, kind, meta)["seal_id"]
    except (ImportError, FeatureUnavailable):
        return None
    except Exception as exc:  # noqa: BLE001 - a clash or a provider failure must not lose the content
        log.warning("seal_failed kind=%s error=%s", kind, type(exc).__name__)
        return None


def timestamp_of(db: Session, seal_id: str | None) -> dict | None:
    if not seal_id:
        return None
    try:
        from agora.modules.seal import api as seal_api

        s = seal_api.get_seal(db, seal_id)
    except (ImportError, FeatureUnavailable):
        return None
    return s["timestamp"] if s else None


def check_record(db: Session, seal_id: str, sha256: str, at: str, entry_hash: str) -> dict:
    """Does Agora's own record really hold this time stamp? For checking a proof file, which anybody can make up. The
    caller names the seal and the sealed value, so a yes tells them nothing they did not bring; a no says no more."""
    no = {"recorded": False, "at": None, "outside": "none"}
    from agora.modules.seal import api as seal_api  # off or missing: the route answers "not available"

    bundle = seal_api.proof_bundle(db, seal_id)
    proofs = (bundle or {}).get("proofs") or []
    own = next((p["data"] for p in proofs if p["method"] == "local_chain"), None)
    if own is None or (own["sha256"], own["at"], own["entry_hash"]) != (sha256.lower(), at, entry_hash.lower()):
        return no
    states = {p["status"] for p in proofs if p["method"] != "local_chain"}
    return {"recorded": True, "at": own["at"],
            "outside": "complete" if "complete" in states else "pending" if "pending" in states else "none"}
