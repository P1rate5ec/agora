"""The encrypted package a seller hands over, held on the Agora host outside the database (`AGORA_LTP_HELD_DIR`,
default `<tmp>/agora-ltp`). Only ciphertext is ever written here: AES-256-GCM, a 12-byte nonce followed by the GCM
output, which is what the browser helper `encryptFile` makes. The file is opened in memory for the check and to prove,
before anyone pays, that this package and this key give exactly the listed file.

A folder lives as long as its purchase needs it; `wipe` removes it and `sweep` removes any folder no purchase owns.
If the API runs on several hosts the folder must be on storage they share.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import tempfile
import time
from collections.abc import Iterable
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from agora.core.ids import new_id

SAFE = re.compile(r"^ltpg_[0-9a-f]{32}$")
NONCE, TAG, KEY = 12, 16, 32
OVERHEAD = NONCE + TAG
MAX_PER_SELLER = 4  # packages of the largest size one seller may have waiting at the same time


class HeldError(RuntimeError):
    """The message is safe to show to the member who sent the file."""


def max_artifact_bytes() -> int:
    try:
        mb = int(os.environ.get("AGORA_LTP_MAX_MB", "") or 200)
    except ValueError:
        mb = 200
    return max(1, min(mb, 200)) * 1024 * 1024  # 200 MB is the sealed room's own input limit


def base() -> Path:
    return Path(os.environ.get("AGORA_LTP_HELD_DIR") or os.path.join(tempfile.gettempdir(), "agora-ltp"))


def _own_root() -> Path:
    """The folder, made if needed. The default one sits in a shared place under a known name, so somebody else on this
    computer could have put a link or a folder of their own there first: refuse that."""
    root = base()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not os.environ.get("AGORA_LTP_HELD_DIR"):
        st = os.lstat(root)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid():
            raise HeldError("files cannot be kept on this server right now")
        if st.st_mode & 0o077:
            root.chmod(0o700)
    return root


def _dir(session_id: str | None) -> Path:
    if not SAFE.match(session_id or ""):
        raise HeldError("bad room id")
    return base() / str(session_id)


def open_dir() -> str:
    sid = new_id("ltpg")
    _own_root()
    _dir(sid).mkdir(mode=0o700)
    return sid


def _write(path: Path, data: bytes, mode: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | (os.O_APPEND if mode == "a" else os.O_TRUNC) | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def received(session_id: str | None) -> int:
    try:
        return (_dir(session_id) / "part").stat().st_size
    except (HeldError, OSError):
        return 0


def _room(size: int) -> None:
    if size > max_artifact_bytes() + OVERHEAD:
        raise HeldError(f"the file is larger than {max_artifact_bytes() // (1024 * 1024)} MB")
    if shutil.disk_usage(_own_root()).free < size + 512 * 1024 * 1024:
        raise HeldError("there is no room for this file right now; try again later")


def append(session_id: str, offset: int, chunk: bytes) -> int:
    """Add the next piece. `offset` must be where the last piece ended (0 starts again). Returns bytes received."""
    d = _dir(session_id)
    if not d.is_dir():
        raise HeldError("this room is closed")
    if offset != 0 and offset != received(session_id):
        raise HeldError("the pieces arrived out of order; start the upload again")
    _room(offset + len(chunk))
    _write(d / "part", chunk, "a" if offset else "w")
    return received(session_id)


def take_part(session_id: str) -> bytes:
    try:
        return (_dir(session_id) / "part").read_bytes()
    except OSError as exc:
        raise HeldError("no file has been uploaded yet") from exc


def encrypt(key: bytes, plaintext: bytes) -> bytes:
    nonce = os.urandom(NONCE)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, None)


def decrypt(key: bytes, package: bytes) -> bytes:
    if len(key) != KEY or len(package) < OVERHEAD:
        raise HeldError("the encrypted file does not open with the key you handed over")
    try:
        return AESGCM(key).decrypt(package[:NONCE], package[NONCE:], None)
    except InvalidTag as exc:
        raise HeldError("the encrypted file does not open with the key you handed over") from exc


def store(session_id: str, key: bytes, package: bytes, expected_sha256: str) -> dict:
    """Keep `package` only if it opens with `key` to exactly the listed file."""
    d = _dir(session_id)
    if not d.is_dir():
        raise HeldError("this room is closed")
    _room(len(package))
    if hashlib.sha256(decrypt(key, package)).hexdigest() != expected_sha256:
        raise HeldError("this is not the file you listed: its checksum is different")
    _write(d / "package.new", package, "w")
    os.replace(d / "package.new", d / "package")
    (d / "part").unlink(missing_ok=True)
    return {"sha256": hashlib.sha256(package).hexdigest(), "size": len(package)}


def package_path(session_id: str | None) -> Path | None:
    try:
        p = _dir(session_id) / "package"
    except HeldError:
        return None
    return p if p.is_file() else None


def open_package(session_id: str, key: bytes, expected_sha256: str) -> bytes:
    """The plaintext, in memory only, proven again to be the listed file."""
    p = package_path(session_id)
    if p is None:
        raise HeldError("the seller has not placed the file yet")
    data = decrypt(key, p.read_bytes())
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise HeldError("the held file no longer matches the listing")
    return data


def wipe(session_id: str | None) -> bool:
    """True when nothing is left on disk."""
    if not session_id or not SAFE.match(session_id):
        return True
    d = _dir(session_id)
    shutil.rmtree(d, ignore_errors=True)
    return not d.exists()


def held_bytes(session_ids: Iterable[str | None]) -> int:
    total = 0
    for sid in session_ids:
        p = package_path(sid)
        total += (p.stat().st_size if p else 0) + received(sid)
    return total


def sweep(live: set[str], older_than_s: int = 86_400) -> int:
    """Remove folders that belong to no live purchase (a crash between the folder and the database row)."""
    n = 0
    root = base()
    if not root.is_dir():
        return 0
    for d in root.iterdir():
        try:
            if SAFE.match(d.name) and d.name not in live and time.time() - d.stat().st_mtime > older_than_s:
                n += int(wipe(d.name))
        except OSError:
            continue
    return n
