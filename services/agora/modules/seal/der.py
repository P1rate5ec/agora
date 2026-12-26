"""The few lines of DER that RFC 3161 needs: build a request, read an answer. Strict: definite lengths only, bounded."""
from __future__ import annotations

from dataclasses import dataclass


class DerError(ValueError):
    pass


def tlv(tag: int, value: bytes) -> bytes:
    n = len(value)
    if n < 0x80:
        return bytes([tag, n]) + value
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([tag, 0x80 | len(b)]) + b + value


def der_int(n: int) -> bytes:
    return tlv(0x02, n.to_bytes((n.bit_length() + 8) // 8 or 1, "big"))


@dataclass
class Node:
    tag: int
    value: bytes
    raw: bytes

    def children(self) -> list[Node]:
        out, pos = [], 0
        while pos < len(self.value):
            node, pos = read(self.value, pos)
            out.append(node)
            if len(out) > 2000:
                raise DerError("too many elements")
        return out

    def integer(self) -> int:
        if self.tag != 0x02 or not self.value:
            raise DerError("expected an integer")
        return int.from_bytes(self.value, "big", signed=True)

    def oid(self) -> str:
        if self.tag != 0x06 or not self.value:
            raise DerError("expected an object identifier")
        parts, n = [], 0
        for b in self.value:
            n = (n << 7) | (b & 0x7F)
            if not b & 0x80:
                parts.append(n)
                n = 0
        first = parts[0]
        head = [min(first // 40, 2), first - 40 * min(first // 40, 2)]
        return ".".join(str(x) for x in [*head, *parts[1:]])


def read(data: bytes, pos: int = 0) -> tuple[Node, int]:
    """One element at `pos` and the position after it."""
    start = pos
    if pos + 2 > len(data):
        raise DerError("truncated")
    tag, length = data[pos], data[pos + 1]
    pos += 2
    if tag & 0x1F == 0x1F:
        raise DerError("unsupported tag")
    if length & 0x80:
        n = length & 0x7F
        if n == 0 or n > 4 or pos + n > len(data):
            raise DerError("unsupported length")
        length = int.from_bytes(data[pos:pos + n], "big")
        pos += n
    if pos + length > len(data):
        raise DerError("truncated")
    return Node(tag, data[pos:pos + length], data[start:pos + length]), pos + length
