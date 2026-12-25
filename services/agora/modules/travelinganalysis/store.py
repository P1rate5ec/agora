"""Files of the stand-in "data owner machine" (same host as Agora for now).

- Package archives (`AGORA_TA_PACKAGE_DIR`, default `<tmp>/agora-ta/packages`): the requester uploads the code
  archive (tar.gz) whose sha256 must equal the sealed `code_sha256`. It stands in for the transfer to the owner's
  machine; the runner checks the hash again before every run.
  Deleted as soon as the package ends.
- Datasets (`AGORA_TA_DATA_DIR`, default `<tmp>/agora-ta/data`): `<data dir>/<owner_group_id>/<data_ref>/...`,
  uploaded by the owner group's admins (`datasets.py`) or placed there by an operator. Scoped by group, so a package can
  only name its owner's data.
Agora's database never holds archive or data bytes.
"""
from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path

SAFE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
MAX_ARCHIVE_MB = 50
MAX_DATA_MB = 200
MAX_DATA_FILES = 200


class StoreError(RuntimeError):
    pass


def _base(env: str, sub: str) -> Path:
    return Path(os.environ.get(env) or os.path.join(tempfile.gettempdir(), "agora-ta", sub))


def archive_path(package_id: str) -> Path:
    if not SAFE.fullmatch(package_id):
        raise StoreError("bad package id")
    return _base("AGORA_TA_PACKAGE_DIR", "packages") / f"{package_id}.tar.gz"


def _write(path: Path, data: bytes) -> None:
    """Private from the first byte on (0600 in a 0700 folder), and complete or not there at all."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".part-")  # mkstemp creates with 0600
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except OSError as exc:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise StoreError("the file could not be stored") from exc


def save_archive(package_id: str, data: bytes, code_sha256: str) -> dict:
    if len(data) > MAX_ARCHIVE_MB * 1024 * 1024:
        raise StoreError("archive too large")
    sha = hashlib.sha256(data).hexdigest()
    if sha != code_sha256:
        raise StoreError("archive does not match the sealed code_sha256")
    _write(archive_path(package_id), data)
    return {"sha256": sha, "size": len(data)}


def delete_archive(package_id: str) -> None:
    with contextlib.suppress(FileNotFoundError):
        archive_path(package_id).unlink()


def stored_archives() -> list[str]:
    """Package ids that have code on disk."""
    root = _base("AGORA_TA_PACKAGE_DIR", "packages")
    return [f.name.removesuffix(".tar.gz") for f in root.glob("*.tar.gz")] if root.is_dir() else []


def load_archive(package_id: str, code_sha256: str) -> bytes:
    path = archive_path(package_id)
    if not path.is_file():
        raise StoreError("the code archive has not been uploaded")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != code_sha256:
        raise StoreError("stored archive no longer matches the sealed hash")
    return data


def has_archive(package_id: str) -> bool:
    try:
        return archive_path(package_id).is_file()
    except StoreError:
        return False


def dataset_dir(owner_group_id: str, data_ref: str) -> Path:
    if not SAFE.fullmatch(owner_group_id) or not SAFE.fullmatch(data_ref or "") or data_ref.startswith("."):
        raise StoreError("data_ref must name one of the owner's datasets")
    return _base("AGORA_TA_DATA_DIR", "data") / owner_group_id / data_ref


def load_dataset(owner_group_id: str, data_ref: str) -> dict[str, bytes]:
    """{relative name: bytes}. Regular files only (no symlinks), capped in count and size."""
    root = dataset_dir(owner_group_id, data_ref)
    if not root.is_dir():
        raise StoreError("dataset not found on the owner's machine")
    out: dict[str, bytes] = {}
    total = 0
    paths = sorted(Path(d) / f for d, _dirs, files in os.walk(root, followlinks=False) for f in files)
    for path in paths:
        if path.is_symlink() or not path.is_file() or path.name.startswith(".part-"):
            continue
        rel = path.relative_to(root).as_posix()
        if not all(SAFE.fullmatch(x) for x in rel.split("/")):
            raise StoreError(f"unsupported file name in dataset: {rel[:80]!r}")
        total += path.stat().st_size
        if len(out) >= MAX_DATA_FILES or total > MAX_DATA_MB * 1024 * 1024:
            raise StoreError("dataset too large for this runner")
        out[rel] = path.read_bytes()
    if not out:
        raise StoreError("dataset is empty")
    return out


def _dataset_file(owner_group_id: str, data_ref: str, name: str) -> Path:
    if not SAFE.fullmatch(name) or name.startswith("."):
        raise StoreError("file names may use letters, digits, dots, dashes and underscores")
    return dataset_dir(owner_group_id, data_ref) / name


def save_dataset_file(owner_group_id: str, data_ref: str, name: str, data: bytes) -> dict:
    _write(_dataset_file(owner_group_id, data_ref, name), data)
    return {"name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def delete_dataset_file(owner_group_id: str, data_ref: str, name: str) -> None:
    with contextlib.suppress(FileNotFoundError):
        _dataset_file(owner_group_id, data_ref, name).unlink()


def delete_dataset(owner_group_id: str, data_ref: str) -> None:
    root = dataset_dir(owner_group_id, data_ref)
    if root.is_dir() and not root.is_symlink():
        shutil.rmtree(root)


def dataset_digest(files: dict[str, bytes]) -> str:
    h = hashlib.sha256()
    for name in sorted(files):
        h.update(name.encode() + b"\0" + hashlib.sha256(files[name]).hexdigest().encode() + b"\n")
    return h.hexdigest()
