"""OpenTimestamps: read a calendar's answer, follow it to its attestations, and write a standard .ots file.

A calendar answer is a list of operations that turn our hash into a commitment, ending in an attestation: "pending" at a
calendar, or a Bitcoin block whose merkle root equals the commitment. The operations are recomputed here. Agora does not
run a Bitcoin node, so a block attestation is reported with its height and merkle root for anyone to compare.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

HEADER = b"\x00OpenTimestamps\x00\x00Proof\x00\xbf\x89\xe2\xe8\x84\xe8\x92\x94\x01"
PENDING, BITCOIN = bytes.fromhex("83dfe30d2ef90c8e"), bytes.fromhex("0588960d73d71901")
MAX_BYTES = 10_000
URI = re.compile(rb"[A-Za-z0-9.\-_/:]*")  # the characters the format allows in a calendar address


class BadOts(ValueError):
    pass


@dataclass
class Attestation:
    kind: str  # pending | bitcoin | unknown
    message: bytes  # the commitment this attestation is about
    path: bytes  # the operations from our hash to `message`, as written in the file
    raw: bytes  # the attestation itself, as written in the file
    uri: str = ""
    height: int | None = None


@dataclass
class _Reader:
    data: bytes
    pos: int = 0
    found: list[Attestation] = field(default_factory=list)

    def take(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self.data):
            raise BadOts("truncated")
        out = self.data[self.pos:self.pos + n]
        self.pos += n
        return out

    def varint(self) -> int:
        shift = out = 0
        while True:
            b = self.take(1)[0]
            out |= (b & 0x7F) << shift
            if not b & 0x80:
                return out
            shift += 7
            if shift > 35:
                raise BadOts("number too large")

    def varbytes(self, limit: int, least: int = 0) -> bytes:
        n = self.varint()
        if not least <= n <= limit:
            raise BadOts("field has a wrong length")
        return self.take(n)

    def end(self) -> None:
        if self.pos != len(self.data):
            raise BadOts("unexpected bytes")


def varint(n: int) -> bytes:
    out = b""
    while True:
        n, low = n >> 7, n & 0x7F
        out += bytes([low | (0x80 if n else 0)])
        if not n:
            return out


def _attestation(r: _Reader, msg: bytes, path: bytes) -> None:
    start = r.pos - 1
    tag, payload = r.take(8), r.varbytes(8192)
    att = Attestation("unknown", msg, path, r.data[start:r.pos])
    inner = _Reader(payload)
    if tag == PENDING:
        uri = inner.varbytes(1000)
        inner.end()
        if not URI.fullmatch(uri):
            raise BadOts("not a calendar address")
        att.kind, att.uri = "pending", uri.decode("ascii")
    elif tag == BITCOIN:
        att.kind, att.height = "bitcoin", inner.varint()
        inner.end()
        if len(msg) != 32:
            raise BadOts("a block commitment must be 32 bytes")
    r.found.append(att)


def _walk(r: _Reader, msg: bytes, path: bytes, depth: int) -> None:
    if depth > 200 or len(r.found) > 50:
        raise BadOts("too deep")
    tag = r.take(1)[0]
    while tag == 0xFF:
        _step(r, r.take(1)[0], msg, path, depth)
        tag = r.take(1)[0]
    _step(r, tag, msg, path, depth)


def _step(r: _Reader, tag: int, msg: bytes, path: bytes, depth: int) -> None:
    start = r.pos - 1
    if tag == 0x00:
        _attestation(r, msg, path)
        return
    if tag == 0xF0:
        new = msg + r.varbytes(4096, 1)
    elif tag == 0xF1:
        new = r.varbytes(4096, 1) + msg
    elif tag == 0x08:
        new = hashlib.sha256(msg).digest()
    elif tag == 0x02:
        new = hashlib.sha1(msg, usedforsecurity=False).digest()
    else:
        raise BadOts("unknown operation")
    if len(new) > 4096:
        raise BadOts("message too long")
    _walk(r, new, path + r.data[start:r.pos], depth + 1)


def parse(timestamp: bytes, digest: bytes) -> list[Attestation]:
    """Every attestation reached from `digest`; BadOts for anything malformed or empty."""
    if not timestamp or len(timestamp) > MAX_BYTES:
        raise BadOts("empty or too long")
    r = _Reader(timestamp)
    _walk(r, digest, b"", 0)
    r.end()
    return r.found


def ots_file(digest: bytes, path: bytes, tail: bytes) -> bytes:
    """A detached .ots file (SHA-256) for one path; opens in the standard `ots` client."""
    return HEADER + b"\x08" + digest + path + tail


def block_root(message: bytes) -> str:
    """The merkle root as block explorers print it (byte order reversed)."""
    return message[::-1].hex()
