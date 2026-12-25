"""Production start check for keys a module reads straight from the environment and replaces by a throwaway or derived
key when they are missing. That is fine for development; in production, text encrypted or skills signed with such a key
could not be read or checked again after a restart or a change of another secret. Only running modules are checked."""
from __future__ import annotations

import base64
import binascii
import os
from collections.abc import Callable, Iterable


def _fernet_keys(value: str) -> bool:
    """One Fernet key, or several separated by commas (newest first, while a key is being replaced)."""
    from cryptography.fernet import Fernet

    keys = [k.strip() for k in value.split(",") if k.strip()]
    try:
        for k in keys:
            Fernet(k.encode())
    except (ValueError, binascii.Error):
        return False
    return bool(keys)


def _seed32(value: str) -> bool:
    try:
        return len(base64.b64decode(value, validate=True)) == 32
    except (ValueError, binascii.Error):
        return False


# module -> (variable, check, the shape it needs)
MODULE_KEYS: dict[str, tuple[str, Callable[[str], bool], str]] = {
    "outsideear": ("AGORA_OUTSIDEEAR_KEY", _fernet_keys, "a Fernet key (32 random bytes, url-safe base64)"),
    "signedskills": ("AGORA_SKILL_SIGNING_KEY", _seed32, "an Ed25519 seed (32 random bytes, base64)"),
}


def problems(modules: Iterable[str] | None = None) -> list[str]:
    """What is missing or malformed for the running modules (only those in `modules` when given). Never shows a value."""
    from . import release

    wanted = None if modules is None else set(modules)
    out = []
    for module, (name, ok, shape) in MODULE_KEYS.items():
        if (wanted is not None and module not in wanted) or not release.is_running(module):
            continue
        if not ok(os.environ.get(name, "")):
            out.append(f"{name} must be {shape} while {module} is on (infra/scripts/gen-secrets.sh writes one)")
    return out
