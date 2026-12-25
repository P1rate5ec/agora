"""Training text on the training host: `<dataset dir>/<engagement id>/<source id>/data.txt`, one example per line.

Every engagement has its own directory and a training run is given only the files of its own registered sources, by
path and SHA-256. Paths are built from ids the server made; nothing a member types becomes part of a path."""
from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shutil
from pathlib import Path

FILE_NAME = "data.txt"
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
HELD_OUT_SHARE = 10  # every 10th example is kept aside to measure the result


class DataProblem(Exception):
    """`code` is one of failures.TEXT."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class DatasetStore:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()

    def folder(self, engagement_id: str, source_id: str = "") -> Path:
        for part in (engagement_id, *([source_id] if source_id else [])):
            if not _ID.match(part):
                raise ValueError("invalid id")
        p = self.root / engagement_id / source_id if source_id else self.root / engagement_id
        if p.resolve() != p:  # a link anywhere below the root could point at another engagement's data
            raise ValueError("data folder is a link")
        return p

    def path(self, engagement_id: str, source_id: str) -> Path:
        p = self.folder(engagement_id, source_id) / FILE_NAME
        if p.is_symlink():
            raise ValueError("data file is a link")
        return p

    def put(self, engagement_id: str, source_id: str, data: bytes) -> None:
        p = self.path(engagement_id, source_id)
        p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = p.with_suffix(".part")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        tmp.replace(p)

    def exists(self, engagement_id: str, source_id: str) -> bool:
        try:
            return self.path(engagement_id, source_id).is_file()
        except ValueError:
            return False

    def delete(self, engagement_id: str, source_id: str = "") -> None:
        with contextlib.suppress(FileNotFoundError):
            shutil.rmtree(self.folder(engagement_id, source_id))


def read_examples(path: Path, sha256: str) -> list[str]:
    """The examples of one registered file. The bytes that are used are the bytes that were checked."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError as exc:
        raise DataProblem("data_missing") from exc
    with os.fdopen(fd, "rb") as fh:
        raw = fh.read()
    if hashlib.sha256(raw).hexdigest() != sha256.lower():
        raise DataProblem("data_changed")
    try:
        return [ln for ln in raw.decode("utf-8").splitlines() if ln.strip()]
    except UnicodeDecodeError as exc:
        raise DataProblem("data_not_text") from exc


def load_manifest(files: list[dict]) -> tuple[list[str], list[str]]:
    """(training examples, held-out examples) from [{path, sha256}]."""
    train: list[str] = []
    held: list[str] = []
    for f in files:
        for i, ex in enumerate(read_examples(Path(f["path"]), f["sha256"])):
            (held if i % HELD_OUT_SHARE == HELD_OUT_SHARE - 1 else train).append(ex)
    if len(train) < 2:
        raise DataProblem("data_empty")
    return train, held or train[-1:]
