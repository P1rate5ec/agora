"""Artifact storage interface for training outputs (adapters, weights, metrics). Local filesystem implementation now;
an S3-compatible implementation can be added behind the same interface later. Keys are internal: members only ever see
file names, sizes and SHA-256 fingerprints."""
from __future__ import annotations

import hashlib
import json
import shutil
import struct
from collections.abc import Iterator
from pathlib import Path
from typing import Protocol

CHUNK = 1 << 20


class ArtifactStore(Protocol):
    def put(self, key: str, data: bytes) -> str: ...  # returns a URI
    def get(self, key: str) -> bytes: ...
    def chunks(self, key: str) -> Iterator[bytes]: ...
    def size(self, key: str) -> int: ...
    def list(self, prefix: str) -> list[str]: ...
    def sha256(self, key: str) -> str: ...
    def delete_tree(self, prefix: str) -> None: ...


def model_key(engagement_id: str, job_id: str, name: str = "") -> str:
    """Every model lives under its own engagement and job."""
    return f"models/{engagement_id}/{job_id}" + (f"/{name}" if name else "")


class LocalArtifactStore:
    """Files under `root`. Keys are relative, `/`-separated, and may not escape the root."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not key or key.startswith("/") or not p.is_relative_to(self.root) or p == self.root:
            raise ValueError("invalid artifact key")
        if ".." in Path(key).parts or p != self.root / key:  # a link could lead to another engagement's model
            raise ValueError("invalid artifact key")
        return p

    def put(self, key: str, data: bytes) -> str:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return f"file://{p}"

    def put_file(self, key: str, source: Path) -> None:
        """Copy a (possibly large) file into the store without loading it into memory."""
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, p)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def chunks(self, key: str) -> Iterator[bytes]:
        with self._path(key).open("rb") as fh:
            while block := fh.read(CHUNK):
                yield block

    def size(self, key: str) -> int:
        return self._path(key).stat().st_size

    def list(self, prefix: str) -> list[str]:
        base = self._path(prefix) if prefix else self.root
        if not base.exists():
            return []
        return sorted(str(f.relative_to(self.root)) for f in base.rglob("*") if f.is_file() and not f.is_symlink())

    def sha256(self, key: str) -> str:
        h = hashlib.sha256()
        for block in self.chunks(key):
            h.update(block)
        return h.hexdigest()

    def delete_tree(self, prefix: str) -> None:
        shutil.rmtree(self._path(prefix), ignore_errors=True)


MAX_HEADER = 100_000_000  # the format's own limit


def safetensors_ok(blocks: Iterator[bytes], size: int) -> bool:
    """Whether a safetensors file of `size` bytes has a readable header whose tensors fill the rest exactly."""
    raw = b""
    need = 8
    for block in blocks:
        raw += block
        if len(raw) >= 8:
            need = 8 + struct.unpack("<Q", raw[:8])[0]
            if need > min(size, MAX_HEADER + 8):
                return False
        if len(raw) >= need:
            break
    if len(raw) < need or need <= 8:
        return False
    try:
        header = json.loads(raw[8:need])
        spans = sorted(tuple(t["data_offsets"]) for name, t in header.items() if name != "__metadata__")
        end = 0
        for start, stop in spans:
            if start != end or stop < start:
                return False
            end = stop
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return False
    return bool(spans) and need + end == size


def practice_weights(seed: str) -> bytes:
    """A tiny, valid safetensors file that holds no trained model (one tensor of 8 zeros). Same seed, same bytes."""
    header = {"practice": {"dtype": "F32", "shape": [8], "data_offsets": [0, 32]},
              "__metadata__": {"practice": "true", "note": "Practice file. No model was trained.", "seed": seed}}
    raw = json.dumps(header, sort_keys=True).encode()
    raw += b" " * (-len(raw) % 8)
    return struct.pack("<Q", len(raw)) + raw + b"\0" * 32


class PracticeStore:
    """Artifacts of the practice backend: made from the key each time, so nothing is written to disk and the API and
    the worker always agree on the fingerprint."""

    NAMES = ("adapter_model.safetensors",)

    def get(self, key: str) -> bytes:
        parts = key.split("/")
        if len(parts) != 4 or parts[0] != "models" or parts[3] not in self.NAMES:
            raise FileNotFoundError("no such practice file")
        return practice_weights(parts[2])

    def put(self, key: str, data: bytes) -> str:
        raise ValueError("the practice store is read-only")

    def chunks(self, key: str) -> Iterator[bytes]:
        yield self.get(key)

    def size(self, key: str) -> int:
        return len(self.get(key))

    def list(self, prefix: str) -> list[str]:
        return [f"{prefix.rstrip('/')}/{n}" for n in self.NAMES]

    def sha256(self, key: str) -> str:
        return hashlib.sha256(self.get(key)).hexdigest()

    def delete_tree(self, prefix: str) -> None:
        return None
