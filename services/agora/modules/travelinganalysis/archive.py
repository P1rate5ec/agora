"""What is inside an uploaded code archive, checked on the server before anyone is asked to review it.

The archive is unpacked into memory-capped temporary space only; nothing in it is ever run or written under its own
name here. Refused: anything but plain files and folders, absolute or `..` paths, two entries with one name, odd
characters in names, too many files, and archives that unpack to far more than they weigh.
"""
from __future__ import annotations

import hashlib
import io
import re
import tarfile
import tempfile
import unicodedata
import zlib
from collections.abc import Iterator
from typing import IO

MAX_FILES = 300
MAX_UNPACKED = 64 * 1024 * 1024
MAX_PREVIEW = 200_000
_PART = re.compile(r"[A-Za-z0-9._-]{1,100}")
_CHUNK = 256 * 1024


class ArchiveError(ValueError):
    pass


def _unzip(data: bytes) -> IO[bytes]:
    out: IO[bytes] = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)  # noqa: SIM115 - returned open
    z = zlib.decompressobj(wbits=31)
    total, chunk = 0, data
    try:
        while chunk and not z.eof:
            piece = z.decompress(chunk, _CHUNK)
            total += len(piece)
            if total > MAX_UNPACKED:
                raise ArchiveError("the archive unpacks to too much data")
            out.write(piece)
            chunk = z.unconsumed_tail
    except zlib.error as exc:
        raise ArchiveError("this is not a readable .tar.gz archive") from exc
    if not z.eof or z.unused_data.strip(b"\0"):
        raise ArchiveError("this is not one complete .tar.gz archive")
    out.seek(0)
    return out


def _clean(name: str) -> str:
    if name.startswith("/") or "\\" in name:
        raise ArchiveError("the archive contains an unsafe path")
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if ".." in parts:
        raise ArchiveError("the archive contains an unsafe path")
    if not all(_PART.fullmatch(p) for p in parts):
        raise ArchiveError("file names in the archive may use letters, digits, dots, dashes and underscores")
    return "/".join(parts)


def _files(data: bytes) -> Iterator[tuple[str, bytes]]:
    seen: dict[str, bool] = {}  # folded path -> is a file
    n = 0
    try:
        with _unzip(data) as raw, tarfile.open(fileobj=raw, mode="r:") as tf:
            for m in tf:
                n += 1
                if n > MAX_FILES * 2:
                    raise ArchiveError(f"at most {MAX_FILES} files")
                if not (m.isreg() or m.isdir()) or m.issparse():
                    raise ArchiveError("the archive may only contain plain files and folders (no links)")
                path = _clean(m.name)
                if m.isdir():
                    if seen.get(path.casefold()):
                        raise ArchiveError("the archive contains the same name twice")
                    seen[path.casefold()] = False
                    continue
                parents = path.casefold().split("/")[:-1]
                if not path or path.casefold() in seen or any(
                        seen.get("/".join(parents[: i + 1])) for i in range(len(parents))):
                    raise ArchiveError("the archive contains the same name twice")
                for i in range(len(parents)):
                    seen["/".join(parents[: i + 1])] = False
                seen[path.casefold()] = True
                src = tf.extractfile(m)
                body = src.read() if src else b""
                if len(body) != m.size:
                    raise ArchiveError("the archive is cut off")
                yield path, body
    except (tarfile.TarError, EOFError, UnicodeError, OSError) as exc:
        raise ArchiveError("this is not a readable .tar.gz archive") from exc


def _is_text(body: bytes) -> bool:
    if b"\0" in body[:8192]:
        return False
    try:
        body.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def inspect(data: bytes, entrypoint: str) -> list[dict]:
    """[{"path", "size", "sha256", "text"}] of a safe archive that holds the entrypoint, else ArchiveError."""
    out = [{"path": p, "size": len(b), "sha256": hashlib.sha256(b).hexdigest(), "text": _is_text(b)}
           for p, b in _files(data)]
    if not out:
        raise ArchiveError("the archive is empty")
    if len(out) > MAX_FILES:
        raise ArchiveError(f"at most {MAX_FILES} files")
    if _clean(entrypoint) not in [f["path"] for f in out]:
        raise ArchiveError(f"the archive has no file named {entrypoint}")
    return sorted(out, key=lambda f: str(f["path"]))


def hidden_characters(text: str) -> bool:
    """Characters that make code look different from what it does: bidirectional controls, zero-width, control codes."""
    return any(unicodedata.category(c) in ("Cf", "Cc", "Co", "Cn") and c not in "\n\r\t"
               for c in text.removeprefix("\ufeff"))


def read_file(data: bytes, path: str) -> dict:
    """{"path", "text", "truncated", "hidden_characters", "size"}; text is None for a file that is not text."""
    for p, body in _files(data):
        if p != path:
            continue
        if not _is_text(body):
            return {"path": p, "text": None, "truncated": False, "hidden_characters": False, "size": len(body)}
        text = io.TextIOWrapper(io.BytesIO(body), encoding="utf-8", newline="").read()
        return {"path": p, "text": text[:MAX_PREVIEW], "truncated": len(text) > MAX_PREVIEW,
                "hidden_characters": hidden_characters(text), "size": len(body)}
    raise ArchiveError("no such file in the archive")
