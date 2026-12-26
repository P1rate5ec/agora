"""The recovery-key backup: the member's vault key, encrypted on the device under a key made from the recovery key.

A backup is the only way back to what is locked with the vault key inside it, so nothing here destroys one by accident:
- replacing needs the `key_check` of the backup being replaced and a recent sign-in (a stolen session cannot do it quietly);
- when the new backup holds ANOTHER vault key, the earlier backup is kept beside it (`previous`): entries still locked to
  the earlier key stay recoverable with the earlier recovery key, until the member deletes that backup on purpose;
- when it holds the same vault key (a new recovery key after a leak), the old one is dropped: it must stop working.
The server cannot look inside a backup. `key_fingerprint` is the client's word for which (public) key it holds.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.notify import notify

from .keys import fingerprint
from .models import VaultBackup, VaultKeyHistory
from .service import aware, get_key, lock_member
from .wire import check_b64

BACKUP_VERSION = 1
MAX_BACKUP_B64 = 64_000  # an identity key plus a few device seeds is a few KB
MAX_PREVIOUS = 5
SETTINGS_LINK = "/settings/account#vault-recovery"


class BackupConflict(Exception):
    """409: the caller did not prove that it knows which backup it replaces, or too many are kept."""


class SignInAgain(Exception):
    """401: replacing or deleting a backup needs a recent sign-in."""


def get_backup(db: Session, user_id: str) -> VaultBackup | None:
    return db.execute(select(VaultBackup).where(VaultBackup.user_id == user_id)).scalar_one_or_none()


def _key_at(db: Session, user_id: str, when: datetime) -> str | None:
    """Fingerprint of the key registered at `when` (backups made before clients said which key they hold)."""
    rows = db.execute(select(VaultKeyHistory).where(VaultKeyHistory.user_id == user_id)
                      .order_by(VaultKeyHistory.created_at.desc())).scalars().all()
    for h in rows:
        if aware(h.created_at) <= when and (h.retired_at is None or aware(h.retired_at) > when):  # type: ignore[operator]
            return h.fingerprint
    if not rows:  # registered before the history was kept. A later replacement would show in updated_at: then unknown.
        k = get_key(db, user_id)
        if k is not None and aware(k.updated_at) <= when:  # type: ignore[operator]
            return fingerprint(k.public_key)
    return None


def key_in(db: Session, b: VaultBackup) -> str | None:
    return b.key_fingerprint or _key_at(db, b.user_id, aware(b.updated_at))  # type: ignore[arg-type]


def put_backup(db: Session, user_id: str, ciphertext: str, nonce: str, key_check: str, version: int,
               key_fingerprint: str | None = None, expected_key_check: str | None = None,
               recent_auth: bool = False) -> VaultBackup:
    from .recovery import delete_recovery_set

    if version != BACKUP_VERSION:
        raise ValueError(f"unsupported backup version {version}")
    if len(ciphertext) > MAX_BACKUP_B64:
        raise ValueError("backup too large")
    for value, field in ((ciphertext, "ciphertext"), (nonce, "nonce"), (key_check, "key_check")):
        check_b64(value, field)
    lock_member(db, user_id)
    holds = (key_fingerprint or "").lower() or _key_at(db, user_id, utcnow())
    row = get_backup(db, user_id)
    if row is None:
        row = VaultBackup(user_id=user_id, ciphertext=ciphertext, nonce=nonce, key_check=key_check, version=version,
                          key_fingerprint=holds, previous=[])
        db.add(row)
        db.flush()
        return row
    if (row.ciphertext, row.nonce, row.key_check) == (ciphertext, nonce, key_check):
        return row  # the same request sent twice
    if expected_key_check != row.key_check:
        raise BackupConflict("You already have a recovery key backup, and it is not the one this page was showing. "
                             "Reload and check before you replace it.")
    if not recent_auth:
        raise SignInAgain
    before = key_in(db, row)
    kept = list(row.previous or [])
    if before is None or before != holds:
        kept.insert(0, {**_stored(row), "key_fingerprint": before, "replaced_at": utcnow().isoformat()})
    kept = [p for p in kept if p["key_fingerprint"] is None or p["key_fingerprint"] != holds]
    if len(kept) > MAX_PREVIOUS:
        raise BackupConflict("Backups of several earlier vault keys are kept already. Delete those first.")
    if row.key_check != key_check:  # pieces of the old recovery key do not open the new backup
        delete_recovery_set(db, user_id)
        tell_owner(db, user_id, "Your vault recovery key was replaced", "Your trusted contacts were cleared. "
              + ("The backup of your earlier vault key was kept." if len(kept) else "The old recovery key no longer works."))
    row.ciphertext, row.nonce, row.key_check, row.version = ciphertext, nonce, key_check, version
    row.key_fingerprint, row.previous = holds, kept
    db.flush()
    return row


def delete_backup(db: Session, user_id: str, tell: bool = True) -> bool:
    """Turn recovery off: the backup, earlier ones and the trusted contacts all go."""
    from .recovery import delete_recovery_set

    row = get_backup(db, user_id)
    delete_recovery_set(db, user_id)
    if row is None:
        return False
    db.delete(row)
    db.flush()
    if tell:
        tell_owner(db, user_id, "Vault recovery was turned off", "Your recovery key and trusted contacts no longer work.")
    return True


def delete_previous(db: Session, user_id: str) -> bool:
    """Forget the backups of earlier vault keys; the current one stays."""
    lock_member(db, user_id)
    row = get_backup(db, user_id)
    if row is None or not row.previous:
        return False
    row.key_fingerprint = key_in(db, row)  # before updated_at moves
    row.previous = []
    db.flush()
    tell_owner(db, user_id, "An earlier vault backup was deleted", "The recovery key of your earlier vault key no longer works.")
    return True


def tell_owner(db: Session, user_id: str, title: str, body: str) -> None:
    """Someone with a stolen session could take the way back in away quietly: the member is always told."""
    notify(db, user_id, "security.vault_recovery_changed", title,
           f"{body} If this was not you, change your password and sign out other sessions.", {"link": SETTINGS_LINK})


def _stored(b: VaultBackup) -> dict:
    return {"version": b.version, "ciphertext": b.ciphertext, "nonce": b.nonce, "key_check": b.key_check,
            "created_at": aware(b.created_at).isoformat(), "updated_at": aware(b.updated_at).isoformat()}  # type: ignore[union-attr]


def backup_dict(db: Session, b: VaultBackup) -> dict:
    return {**_stored(b), "key_fingerprint": key_in(db, b), "previous": list(b.previous or [])}
