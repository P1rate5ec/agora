"""The sealed copy of a thank-you: what is sealed, and checking that nothing was altered since."""
from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session

from .models import Assist

SIGNED_FIELDS = ("giver_id", "receiver_id", "text", "context_kind", "context_id", "link")
STATEMENT = ("A seal shows this text existed unaltered by that time, recorded under the giver's account. "
             "It is not legal proof of anything else.")


def seal(db: Session, row: Assist) -> None:
    """Write the canonical copy of `row`, its fingerprint and (when the seal module is there) a timestamped seal."""
    body = {"v": 1, "type": "agora.assist", "id": row.id, "created_at": row.created_at.isoformat()}
    body |= {f: getattr(row, f) for f in SIGNED_FIELDS}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    row.canonical = canonical
    row.sha256 = hashlib.sha256(canonical.encode()).hexdigest()
    try:
        from agora.modules.seal import api as seal_api

        with db.begin_nested():
            row.seal_id = seal_api.seal_payload(db, row.giver_id, canonical.encode(), "assist",
                                                {"assist_id": row.id})["seal_id"]
    except Exception:  # noqa: BLE001 - seal unavailable: keep the hash, no timestamp
        row.seal_id = None
    db.flush()


def _sealed(row: Assist) -> dict[str, Any]:
    try:
        body = json.loads(row.canonical)
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def verify(db: Session, row: Assist) -> dict[str, Any]:
    """hash_ok: the sealed copy matches its fingerprint. text_ok: what Agora shows matches the sealed copy.
    seal_ok: the timestamped seal holds the same fingerprint (None when there is no seal to ask)."""
    data = row.canonical.encode()
    hash_ok = hashlib.sha256(data).hexdigest() == row.sha256
    body = _sealed(row)
    text_ok = body.get("id") == row.id and all(body.get(f) == getattr(row, f) for f in SIGNED_FIELDS)
    seal_ok: bool | None = None
    sealed_at = None
    if row.seal_id:
        try:
            from agora.modules.seal import api as seal_api

            found = seal_api.get_seal(db, row.seal_id)
            seal_ok = bool(found) and found["owner_id"] == row.giver_id and seal_api.verify_payload(
                db, row.seal_id, data)
            sealed_at = found["created_at"] if found else None
        except Exception:  # noqa: BLE001
            seal_ok = None
    return {"assist_id": row.id, "hash_ok": hash_ok, "text_ok": text_ok, "seal_ok": seal_ok,
            "canonical": row.canonical, "sha256": row.sha256, "seal_id": row.seal_id, "sealed_at": sealed_at,
            "ok": hash_ok and text_ok and seal_ok is not False, "statement": STATEMENT}


def matches(row: Assist, text: str) -> bool:
    """Is `text` (a pasted copy) word for word the sealed text? Surrounding space and line-ending style are ignored."""
    given = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    return given == _sealed(row).get("text")
